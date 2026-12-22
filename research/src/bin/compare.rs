//! Matched outcomes, not a cross-engine throughput contest.
use chronos_core::{Policy, Scenario, run};
use chronos_models::Checkout;
use chronos_research::{Journal, Memory, Sql, handle, send};
use rusqlite::Connection;
use serde_json::json;
use stateright::{Checker, Model, Property};
use std::path::{Path, PathBuf};

struct Counter(bool);
#[derive(Debug, Hash, Clone, Copy, PartialEq, Eq)]
struct Registers {
    pc: [u8; 2],
    local: [u8; 2],
    count: u8,
}
impl Model for Counter {
    type Action = usize;
    type State = Registers;
    fn init_states(&self) -> Vec<Registers> {
        vec![Registers {
            pc: [0; 2],
            local: [0; 2],
            count: 0,
        }]
    }
    fn actions(&self, s: &Registers, a: &mut Vec<usize>) {
        for i in 0..2 {
            if s.pc[i] < 3 {
                a.push(i)
            }
        }
    }
    fn next_state(&self, s: &Registers, i: usize) -> Option<Registers> {
        let mut t = *s;
        match s.pc[i] {
            0 => t.local[i] = s.count,
            1 if self.0 => t.count += 1,
            1 => t.local[i] += 1,
            2 if !self.0 => t.count = t.local[i],
            _ => (),
        }
        t.pc[i] += 1;
        Some(t)
    }
    fn properties(&self) -> Vec<Property<Self>> {
        vec![Property::always(
            "no lost update",
            |_: &Self, s: &Registers| s.pc != [3, 3] || s.count == 2,
        )]
    }
}
fn turmoil_case(d: bool, reboot: bool) -> u32 {
    use turmoil::net::{TcpListener, TcpStream};
    let mut sim = turmoil::Builder::new().build();
    let n = std::rc::Rc::new(std::cell::Cell::new(0));
    let capture = n.clone();
    sim.host("worker", move || async move {
        let listener = TcpListener::bind("0.0.0.0:9000").await?;
        let mut db = Memory::default();
        let mut cache = None;
        for i in 0..2 {
            let (s, _) = listener.accept().await?;
            if i == 1 && reboot {
                cache = None
            }
            handle(s, &mut db, &mut cache, d, i == 0).await?;
        }
        std::future::pending::<turmoil::Result<()>>().await
    });
    sim.client("client", async move {
        tokio::time::sleep(std::time::Duration::from_millis(5)).await;
        for i in 0..2 {
            capture.set(send(TcpStream::connect(("worker", 9000)).await?, i == 0).await?)
        }
        Ok(())
    });
    sim.run().unwrap();
    n.get()
}
#[tokio::main(flavor = "current_thread")]
async fn live(d: bool, reboot: bool, path: PathBuf) -> u32 {
    use tokio::net::{TcpListener, TcpStream};
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    let mut cache = None;
    let mut result = 0;
    for i in 0..2 {
        let mut db = Sql(path.clone());
        if i == 1 && reboot {
            cache = None
        }
        let (client, server) = tokio::join!(
            async { send(TcpStream::connect(addr).await.unwrap(), i == 0).await },
            async {
                handle(
                    listener.accept().await.unwrap().0,
                    &mut db,
                    &mut cache,
                    d,
                    i == 0,
                )
                .await
            }
        );
        server.unwrap();
        result = client.unwrap();
    }
    let audit = tokio::fs::read(&path).await.unwrap();
    assert!(audit.starts_with(b"SQLite format 3"));
    let actual: u32 = Connection::open(&path)
        .unwrap()
        .query_row("SELECT COUNT(*) FROM ledger", [], |r| r.get(0))
        .unwrap();
    assert_eq!(result, actual);
    result
}

// This child is always the comparison executable itself. Its only listener is loopback.
struct PauseOnCommit(Sql);
impl Journal for PauseOnCommit {
    fn commit(&mut self, k: u64, d: bool) -> std::io::Result<u32> {
        let n = self.0.commit(k, d)?;
        println!("committed {n}");
        // Never respond before the parent terminates this process.
        std::thread::sleep(std::time::Duration::from_secs(10));
        Err(std::io::Error::other("controller timed out"))
    }
}
#[tokio::main(flavor = "current_thread")]
async fn worker(path: PathBuf, d: bool, pause: bool) {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    println!("{}", listener.local_addr().unwrap());
    let task = async {
        let stream = listener.accept().await.unwrap().0;
        if pause {
            handle(stream, &mut PauseOnCommit(Sql(path)), &mut None, d, false).await
        } else {
            handle(stream, &mut Sql(path), &mut None, d, false).await
        }
    };
    tokio::time::timeout(std::time::Duration::from_secs(10), task)
        .await
        .unwrap()
        .unwrap()
}
fn restart_process(path: PathBuf, d: bool) -> u32 {
    use std::io::{BufRead, Read, Write};
    use std::process::{Command, Stdio};
    let mut answer = 0;
    for stage in ["pause", "respond"] {
        let mut child = Command::new(std::env::current_exe().unwrap())
            .arg("worker")
            .arg(&path)
            .arg(d.to_string())
            .arg(stage)
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let mut lines = std::io::BufReader::new(child.stdout.take().unwrap()).lines();
        let addr: std::net::SocketAddr = lines.next().unwrap().unwrap().parse().unwrap();
        assert!(addr.ip().is_loopback());
        let mut socket = std::net::TcpStream::connect(addr).unwrap();
        socket
            .set_read_timeout(Some(std::time::Duration::from_secs(15)))
            .unwrap();
        socket.write_all(&42u64.to_be_bytes()).unwrap();
        if stage == "pause" {
            assert_eq!(lines.next().unwrap().unwrap(), "committed 1");
            child.kill().unwrap();
            assert!(!child.wait().unwrap().success());
            let mut buf = [0u8; 4];
            assert_eq!(socket.read(&mut buf).unwrap(), 0);
        } else {
            let mut buf = [0; 4];
            socket.read_exact(&mut buf).unwrap();
            answer = u32::from_be_bytes(buf);
            assert!(child.wait().unwrap().success());
        }
        let actual: u32 = Connection::open(&path)
            .unwrap()
            .query_row("SELECT COUNT(*) FROM ledger", [], |r| r.get(0))
            .unwrap();
        assert_eq!(actual, if stage == "pause" { 1 } else { answer });
    }
    answer
}
fn main() {
    let args: Vec<_> = std::env::args_os().collect();
    if args.len() == 5 && args[1] == "worker" {
        return worker(
            args[2].clone().into(),
            args[3] == "true",
            args[4] == "pause",
        );
    }

    let dir = std::env::temp_dir().join(format!("chronos-lab-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let mut rows = vec![];
    for durable in [false, true] {
        let tag = if durable { "fixed" } else { "bad" };
        let plan = std::fs::read(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join(format!("../examples/protocols/increment-{tag}.json")),
        )
        .unwrap();
        let chk = Counter(durable).checker().threads(1).spawn_bfs().join();
        let r = chronos_search::explorer::explore(
            &serde_json::from_slice(&plan).unwrap(),
            10000,
            false,
            false,
        )
        .unwrap();
        let bad = chk.discovery("no lost update").is_some();
        assert_eq!(bad, !durable);
        assert_eq!(r["status"], if bad { "violation" } else { "safe" });
        rows.push(json!({"case":"two-client increment","atomic":durable,"stateright_found_violation":bad,"chronos":r["status"],"stateright_visited":chk.unique_state_count(),"chronos_visited":r["states"]}));
        for reboot in [false, true] {
            let mut s = Scenario::parse(include_bytes!("../../../examples/retry.json")).unwrap();
            s.policy = if durable {
                Policy::Durable
            } else {
                Policy::Volatile
            };
            s.faults = vec![chronos_core::Fault::DropAck {
                id: "lost".into(),
                attempt: 1,
            }];
            if reboot {
                s.faults.push(chronos_core::Fault::Outage {
                    id: "restart".into(),
                    start_ms: 20,
                    end_ms: 30,
                })
            }
            let n = run(&s, &Checkout).unwrap().events.last().unwrap().state["debits"] as u32;
            let sim = turmoil_case(durable, reboot);
            let real = live(durable, reboot, dir.join(format!("{tag}-{reboot}.db")));
            assert_eq!(
                (n, sim, real),
                if reboot && !durable {
                    (2, 2, 2)
                } else {
                    (1, 1, 1)
                }
            );
            let killed = if reboot {
                let count = restart_process(dir.join(format!("{tag}-restart.db")), durable);
                assert_eq!(count, n);
                Some(count)
            } else {
                None
            };
            rows.push(json!({"process_kill_sqlite":killed,"case":"lost reply then duplicate request","reboot":reboot,"durable":durable,"chronos":n,"turmoil_tcp":sim,"tokio_loopback_sqlite":real}));
        }
    }
    std::fs::remove_dir_all(dir).unwrap();
    println!("{}", serde_json::to_string_pretty(&rows).unwrap())
}
