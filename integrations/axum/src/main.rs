//! Minimal idempotent PUT service. One database per test directory.
use axum::{
    Router,
    extract::{Path, State},
    http::StatusCode,
    routing::put,
};
use chronos_research::{Journal, Sql};
use std::path::PathBuf;
async fn write(
    State((path, durable)): State<(PathBuf, bool)>,
    Path(key): Path<u64>,
) -> Result<String, StatusCode> {
    tokio::task::spawn_blocking(move || Sql(path).commit(key, durable))
        .await
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?
        .map(|v| v.to_string())
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let path = std::env::args_os().nth(1).expect("database path");
    let durable = match std::env::args().nth(2).as_deref() {
        Some("durable") => true,
        Some("raw") => false,
        _ => panic!("use durable or raw"),
    };
    let app = Router::new()
        .route("/ledger/{key}", put(write))
        .with_state((PathBuf::from(path), durable));
    let server = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    println!("{}", server.local_addr().unwrap());
    axum::serve(server, app).await.unwrap();
}
