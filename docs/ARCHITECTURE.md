# Chronos Architecture

Chronos is a deterministic, local Rust simulator and verifier for distributed service models, finite concurrent programs, and completed read/write register histories. It is engineered around content-addressed evidence bundles (`chronos.bundle/2`), canonical JSON encodings, and strict replay verification.

## Workspace Layout

| Crate / Path | Role |
|---|---|
| `crates/core` | Ordered discrete-event scheduler (`BTreeMap<(u64, u64), Event>`), scenario validation (`chronos.scenario/1`), immutable copy-on-write state snapshots, `Model` trait, fault injection, and `lab` primitives (`Clock`, `Disk`). |
| `crates/models` | Registered service models: `checkout/1`, `checkout/2`, `queue/1`, and `routes/1`. |
| `crates/search` | Deterministic fault sweeps (`checkout-v1`, `outage-v2`, `guided-v2`), delta-style fault reducer, finite interleaving explorer (`bfs`, `dfs`, `--por`, `--dpor`), register linearizability checker (`history`), and temporal property auditor (`audit`). |
| `crates/evidence` | Atomic staging-directory publication, BLAKE3 digest chaining, streaming/indexed readers, canonical compact JSON serialization, and strict replay verifier. |
| `crates/cli` | `chronos` binary exposing all simulation, verification, exploration, replay, comparison, snapshot, and campaign commands with structured exit codes (`0`–`5`) and `--json` output. |
| `crates/web` | WebAssembly bridge (`wasm32-unknown-unknown`) compiling the exact same Rust models and reducer for offline execution in `Chronos-Studio.html`. |
| `studio/` | Single-file offline HTML/JS/CSS template populated by `tools/studio.py` and `chronos studio`/`demo`/`compare`. |
| `bench/` | Evaluation harnesses: `holdout_eval.py`, `mutations.py`, `protocols.py`, `incidents.json`, `tlc/`, `porcupine/`, and `report.py` (`ChronosBench.html`). |
| `integrations/` | Live loopback service wrappers (Axum HTTP + SQLite, PostgreSQL, gRPC + Redis) and reusable Python adapter contract (`adapter.py`). |
| `research/` | Isolated Cargo workspace for Turmoil 0.6.6, Stateright 0.30.2, Tokio/SQLite restart harness (`compare.rs`), and cooperative thread scheduler. |
| `vscode/` | Packaged VS Code extension (`chronos-replay-0.3.0.vsix`) routing saved JSON artifacts to the local `chronos` CLI. |

## Execution Pipeline

```mermaid
flowchart LR
    S["Scenario JSON (chronos.scenario/1)"] --> V["Validation (crates/core)"]
    V --> Q["Ordered Event Queue (due_ms, enqueue_id)"]
    Q --> M["Model::step (immutable world -> effects)"]
    M --> P["Monitor & Completion Predicate"]
    P --> E["Evidence Writer (chronos.bundle/2)"]
    E --> R["Strict Replay (ev::verify)"]
    R --> O["Studio / Audit / Compare / Reduce"]
```

### Determinism & Canonical Hashing

- Every transition pops the earliest `(due_ms, enqueue_id)` event from a `BTreeMap`. Equal virtual times break ties strictly by insertion order.
- Outages count at crash; partitions discard arrivals in `[start_ms, end_ms)`; ACK drops trigger at flush; delays and duplicates apply at scheduling.
- `chronos.bundle/2` writes `scenario.json`, `events.jsonl`, `choices.jsonl` (empty; all randomness is confined to the search planner), and `manifest.json` last in a staging directory before renaming atomically.
- Event transitions chain the prior digest, ordered input, effects, outcome, fault activation list, and projected state into a BLAKE3 hash over compact, sorted-key UTF-8 JSON.
- Parallel `chronos test` campaigns partition `1–1,000,000` trials into blocks of up to `1,000` with seed `(base_seed + block_index) mod 2^64`, ensuring worker-count invariance (verified across 1/2/4 workers in `work/bench-runtime.json`: campaign SHA-256 `ec2115640ffd9cb4fe9bddc4d7d76359468a5bf7496e5cc6a5f21a33dcf88d11`).

## Memory & Resource Bounds

| Limit | Bound |
|---|---|
| Queued inputs | 4,096 |
| Effects per step | 64 |
| Entries per actor store | 1,024 |
| Retained trace JSON | 64 MiB |
| Streaming callback record | 1 MiB (no aggregate retained limit) |
| Finite explorer program | 1 MiB, 32 processes, 128 registers, 256 instructions |
| Finite explorer default budget | 50,000 states (hard cap 100,000; state × (regs + procs) ≈ 1.5M) |
| History checker | 1–63 completed register operations |
| Audit vector clocks | 10,000 records |

## Trust Boundaries & Non-Goals

- Chronos executes explicit, trusted service models. It does **not** record arbitrary running OS binaries, checkpoint live processes, or verify production payment networks.
- Evidence bundles are unsigned; regression baselines require a trusted copy or externally pinned digest (e.g., `resume --digest`).
- Snapshots copy immutable references on clone and copy the affected full queue or host map on first mutation (no per-page copy-on-write).
- Internal Cargo package version remains `0.3.0` to preserve strict `chronos.bundle/2` replay compatibility with frozen `validation/demo/*` manifests.
