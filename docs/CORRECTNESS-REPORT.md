# Correctness Report

This report summarizes all verified correctness results grounded in `work/baseline-results/result.json`, `work/live-partial.json`, `VALIDATION.md`, and frozen `validation/*.json` records.

## Baseline & Qualification Summary (`work/baseline-results/result.json`)

- **Host**: macOS (`Darwin` `25.6.0`, `arm64`), Python `3.12.14`, Rust `1.88.0`
- **Overall baseline `mac_checks.py` run**: `17 / 18` passed, `1` failed (`services` exited `1` due to `ModuleNotFoundError: No module named 'pgserver'` in the baseline run).
- **Duration of key suites**:
  - `qualify`: passed (`192.074 s`, exit `0`) — `cargo fmt`, `clippy`, release tests, Python oracle tests, 800-cell timing grid, 6/6 frozen digests
  - `debug`: passed (`42.291 s`, exit `0`) — `cargo test --workspace --locked`
  - `docs`: passed (`1.932 s`, exit `0`) — `cargo doc --workspace --no-deps --locked`
  - `extended`: passed (`183.816 s`, exit `0`) — Stateright, Turmoil, SQLite restart, differential, dynamic, mutations, acceptance
  - `axum-tests`: passed (`1.942 s`, exit `0`)
  - `stress`: passed (`272.960 s`, exit `0`) — 1M events + 1M campaign + matched durable controls

## Differential, Dynamic & Mutation Agreement

| Suite | Corpus Size | Verdict Match | Detail |
|---|---:|---:|---|
| Differential (`validation/differential.json`) | 864 comparisons | 864 / 864 | 16 fixtures + 200 generated programs across BFS/DFS × POR on/off vs independent Python oracle |
| Dynamic (`validation/dynamic.json`) | 216 comparisons | 216 / 216 | 170 violating, 46 safe under `--dpor` |
| Mutations (`validation/mutations.json`) | 338 variants | 338 / 338 | 142 violating, 196 safe under `--dpor` (synthetic edits to known examples) |
| Timing grid (`checkout-v1`) | 800 cells | 800 / 800 | 50 volatile violations, 0 durable violations |
| Register linearizability (`validation/porcupine.json`) | 81 histories | 81 / 81 | 33 accepted, 48 rejected (matches brute-force & Porcupine 1.1.0) |
| Frozen event digests (`validation/demo/*`) | 6 bundles | 6 / 6 | Exact BLAKE3 digest match |

## Million-Case Matched Campaign (`VALIDATION.md`)

1,000 batches × 1,000 plans (`seeds 42..=1041`, `examples/campaign.json`):

| Configuration | Confirmed | Duplicate Debit | Inconclusive |
|---|---:|---:|---:|
| Volatile, 3 attempts | 499,472 | 495,306 | 5,222 |
| Durable, 3 attempts | 994,778 | 0 | 5,222 |
| Durable, 4 attempts | 1,000,000 | 0 | 0 |

Both `seed-7392` (`8.310 s`) and `seed-20261221` (`6.229 s`) paired campaigns matched their frozen reference JSONs in `work/baseline-results/result.json`.

## Live Integration Verification (`work/live-partial.json`)

| Service | Raw Stored Count | Durable Stored Count | Status |
|---|---:|---:|---|
| `axum_http_sqlite` | `16` | `8` | Verified live (`events` digest `69700e0354715da4abca971bf3e73940b7d7783887d068a6418297f3a688ad13`) |
| `postgresql` | — | — | **Blocked** (`postgres/initdb binary not found`) |
| `grpc_redis` | — | — | **Blocked** (`redis-server binary not found`) |

> [!WARNING]
> Live PostgreSQL and gRPC+Redis verification remain **blocked** in the recorded `work/live-partial.json` artifact. Multi-host fault injection is **pending** (single Mac host only). No soundness proof is claimed for arbitrary unbounded inputs.
