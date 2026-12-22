# SDK Guide

Chronos exposes a Rust simulation SDK (`crates/core`) and a reusable local application adapter contract (`integrations/`).

## 1. Implementing a Custom Rust Model

Implement `chronos_core::Model` and execute it with `chronos_core::run(&scenario, &model)`. Complete reference examples live in `crates/core/examples/` (including `pulse.rs` for a custom timer-only model and `pressure.rs` for million-event streaming).

Key contract requirements (from `PROTOCOL.md`):

- Declare the actor set and a single root event.
- `step` receives immutable local state and returns ordered writes, timers, or messages.
- Each step consumes a private copy of the world; if a transition fails, the state is discarded.
- Monitors inspect resulting host state after every transition to detect violations.
- Completion predicates are separate from invariant monitors: an empty queue without confirmation or an exhausted event budget yields `inconclusive` (never `pass`).

```sh
cargo run --release --locked --example pulse
cargo run --release --locked --example pressure
cargo run --release --locked --example paired -- 7392
```

## 2. Deterministic Lab Primitives (`chronos_core::lab`)

In addition to reliable atomic writes used by built-in service models, `chronos_core::lab` provides opt-in fault primitives:

- **`Clock`** — converts global virtual milliseconds using a signed skew and a positive drift rate in parts per million.
- **`Disk`** — buffers named byte arrays. `Sync` can commit atomically, fail, or write a prefix with the old suffix (simulated torn write). `Crash` discards all unsynced buffers.

In the isolated `research/` workspace (`research/src/scheduler.rs`), a cooperative thread scheduler controls native Rust threads by issuing one step permit per user-defined step and waiting for completion. Steps must terminate without blocking on other steps.

## 3. Checkpoints & Streaming Traces

- Checkpoints (`checkpoint/1`) clone three immutable references (`BTreeMap` queue, host stores, counters) and copy the full mutated map on first write.
- Restore requires an independently trusted digest (`chronos resume --digest <hex>`) and validates bounds, actor set, and pending identity.
- Streaming callbacks avoid the 64 MiB aggregate retained-trace cap while enforcing a 1 MiB per-record limit and scenario event bound.

## 4. Python Live Service Adapter (`integrations/`)

`integrations/README.md` describes how to attach local loopback applications using `exercise` in `integrations/live.py`:

- Provide a `write(key: int)` callback and a `read() -> int` callback returning the stored row/element count.
- Use a fresh disposable namespace per run.
- `integrations/live.py` groups delivery records from a verified `routes/1` bundle by virtual time and executes each batch concurrently against both raw and protected implementations, verifying stored counts independently of transport return codes.

Built-in live adapters tested in `tools/services.py`:

| Transport | Raw control | Protected control |
|---|---|---|
| HTTP `PUT` via Axum on Tokio | SQLite `INSERT` | Transactional insert-if-absent |
| `psycopg` to PostgreSQL | Insert into unkeyed table | Primary key + `ON CONFLICT DO NOTHING` |
| Unary gRPC (1-byte payload) | Redis list append | Redis `SADD` set membership |

> [!NOTE]
> A zero-dependency Node.js adapter (`integrations/sdk_node.js`) and 10 local reference application workloads (`integrations/reference_apps.py`) are being added on the `@apps` branch; they are local reference workloads, not independent external open-source applications.
