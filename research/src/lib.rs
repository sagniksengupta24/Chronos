//! Single-request retry service, shared by the loopback and simulated transports.
use rusqlite::Connection;
use std::path::{Path, PathBuf};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
// Only the storage and transport vary. Client operations and the decision to
// commit or suppress a key are shared across virtual and live streams.
pub trait Journal {
    fn commit(&mut self, key: u64, durable: bool) -> std::io::Result<u32>;
}
#[derive(Default)]
pub struct Memory {
    entries: Vec<u64>,
}
impl Journal for Memory {
    fn commit(&mut self, k: u64, d: bool) -> std::io::Result<u32> {
        if !(d && self.entries.contains(&k)) {
            self.entries.push(k)
        }
        Ok(self.entries.len() as u32)
    }
}
pub struct Sql(pub PathBuf);
impl Journal for Sql {
    fn commit(&mut self, k: u64, d: bool) -> std::io::Result<u32> {
        fn tx(path: &Path, k: u64, d: bool) -> rusqlite::Result<u32> {
            let mut db = Connection::open(path)?;
            db.execute_batch("CREATE TABLE IF NOT EXISTS ledger(k INTEGER NOT NULL);")?;
            let t = db.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
            t.execute("INSERT INTO ledger(k) SELECT ?1 WHERE ?2=0 OR NOT EXISTS(SELECT 1 FROM ledger WHERE k=?1)",rusqlite::params![k,d])?;
            let n = t.query_row("SELECT COUNT(*) FROM ledger", [], |row| row.get(0))?;
            t.commit()?;
            Ok(n)
        }
        tx(&self.0, k, d).map_err(std::io::Error::other)
    }
}
pub async fn handle<T: tokio::io::AsyncRead + tokio::io::AsyncWrite + Unpin>(
    mut socket: T,
    j: &mut impl Journal,
    volatile: &mut Option<u64>,
    d: bool,
    discard: bool,
) -> std::io::Result<()> {
    let key = socket.read_u64().await?;
    let count = if !d && *volatile == Some(key) {
        1
    } else {
        let n = j.commit(key, d)?;
        *volatile = Some(key);
        n
    };
    if !discard {
        socket.write_u32(count).await?
    }
    socket.shutdown().await
}
pub async fn send<T: tokio::io::AsyncRead + tokio::io::AsyncWrite + Unpin>(
    mut stream: T,
    discard: bool,
) -> std::io::Result<u32> {
    stream.write_u64(42).await?;
    if discard {
        let mut b = [0];
        if stream.read(&mut b).await? != 0 {
            return Err(std::io::Error::other("unexpected ACK"));
        }
        Ok(0)
    } else {
        stream.read_u32().await
    }
}
pub mod scheduler;
