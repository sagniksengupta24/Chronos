//! Deterministic, single-threaded model runner. No host I/O.
mod engine;
mod scenario;
pub use engine::*;
pub use scenario::*;
use serde::Serialize;

pub type Result<T> = std::result::Result<T, String>;
pub fn canonical<T: Serialize>(x: &T) -> String {
    serde_json::to_value(x)
        .expect("serializable protocol types")
        .to_string()
}
pub fn digest(x: &[u8]) -> String {
    blake3::hash(x).to_hex().to_string()
}
pub fn trace_digest(t: &Trace) -> String {
    let mut h = blake3::Hasher::new();
    for r in &t.events {
        h.update(canonical(r).as_bytes());
        h.update(b"\n");
    }
    h.finalize().to_hex().to_string()
}
pub mod lab;
