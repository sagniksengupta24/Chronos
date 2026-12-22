# Competitor & External Checker Comparison

Chronos validates its algorithms against matched tasks in four established external tools. Agreement on these tasks confirms consistency of verdicts on shared abstractions—it does **not** establish superiority or general feature parity.

## Verified Matched Comparisons (`VALIDATION.md`, `work/baseline-results/result.json`)

| Tool | Version | Matched Test | Observed Outcome | Baseline Check |
|---|---|---|---|---|
| **Stateright** | `0.30.2` | Two-client lost update & atomic control | Same verdicts; both recorded `22` states (bad) and `28` states (fixed) | `extended` passed (`183.816 s`) |
| **TLC** | `1.7.4` | Separately written TLA+ counter | Same verdicts; TLC counted `21` states vs Chronos `22` (bad); both `28` (fixed) | `tlc` passed (`2.488 s`) |
| **Porcupine** | `1.1.0` | `81` completed single-register histories | `81/81` match (`33` accepted, `48` rejected) | `porcupine` passed (`21.912 s`) |
| **Turmoil** | `0.6.6` | Four one-key TCP retry configurations | Matched Chronos model & Tokio/SQLite counts in all `4` cases | `extended` passed (`183.816 s`) |

## Live Controls Compared

| Control | Test | Observed Outcome |
|---|---|---|
| Child process stop (`research/src/bin/compare.rs`) | Worker killed after SQLite commit, before reply | `2` persisted rows (volatile) vs `1` (durable) |
| Axum HTTP + SQLite (`work/live-partial.json`) | Two waves of 8 keys each | `16` writes (raw) vs `8` (durable) |
| PostgreSQL (`work/live-partial.json`) | Two waves of 8 keys each | **Blocked** (`postgres/initdb binary not found`) |
| gRPC + Redis (`work/live-partial.json`) | Two waves of 8 keys each | **Blocked** (`redis-server binary not found`) |

## Tools Not Benchmarked Head-to-Head

No head-to-head throughput, coverage, or defect-discovery comparisons were executed against:

- **Antithesis** (deterministic hypervisor simulation)
- **FoundationDB** (actor-based deterministic simulation engine)
- **Jepsen** (black-box distributed-systems fault testing)
- **Coyote** (systematic concurrency testing for .NET)

Claims of superiority over these systems are explicitly out of scope.
