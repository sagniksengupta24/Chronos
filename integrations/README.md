# Local application lab

Use Linux x86-64 with Python 3.12 and Rust 1.88. Run as a regular user. The PostgreSQL and Redis binaries come from the pinned Python distributions. Availability of those wheels on other platforms is unverified.

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r integrations/requirements.txt
.venv/bin/python tools/services.py
cargo run --release --locked --manifest-path research/Cargo.toml --bin compare
```

The service test builds both Rust executables, generates a routes/1 workload, replays the saved bundle and checks its digest. It groups delivery records by virtual time, then executes each group concurrently. Eight keys arrive twice. The script checks real stored counts against raw and idempotent controls after all requests finish.

| Transport | Raw control | Protected implementation |
|---|---|---|
| HTTP PUT through Axum on Tokio | SQLite insert | Transactional insert if absent |
| psycopg to PostgreSQL | Insert into unkeyed table | Primary key with conflict handling |
| Generic unary gRPC with a one-byte payload | Redis list append | Redis set membership |

To adapt another local fixture, implement a write callback accepting an integer key and a read callback returning the stored count. Use exercise in live.py and a fresh disposable namespace for each run. The test schedules batches. The host controls the order inside a batch. Raw versus protected is a test distinction and all counts are checked independently of request return codes.

The separate research workspace tests virtual TCP, loopback SQLite, the process crash window, Stateright and cooperative scheduling. The controller terminates only its own test worker and verifies persisted row counts on restart.
