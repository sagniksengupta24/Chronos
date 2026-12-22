# Performance Report

All runtime metrics below come directly from `work/bench-runtime.json` and `work/baseline-results/result.json` measured on macOS `arm64` (`Darwin 25.6.0`, 10-core Apple Silicon, 16 GiB RAM).

## Single-Scenario Check Latency (`work/bench-runtime.json`)

Measured across 3 trials:

| Metric | Value |
|---|---:|
| Raw trial durations | `0.0062 s`, `0.0066 s`, `0.0069 s` |
| Median latency | `0.0066 s` (`6.6 ms`) |
| p95 latency | `0.0069 s` (`6.9 ms`) |
| Peak RSS (`max_rss_bytes`) | `2,965,504` bytes (`~2.83 MiB`) |

## Parallel Campaign Throughput (`work/bench-runtime.json`)

10,000-trial campaign (`campaign_runs: 10000`), 3 trials per worker count:

| Workers | Raw Trials (s) | Median (s) | p95 (s) | Median Throughput (runs/s) | Peak RSS (`bytes` / `MiB`) | Campaign SHA-256 |
|---:|---|---:|---:|---:|---:|---|
| `1` | `0.5317`, `0.5422`, `0.5220` | `0.5317` | `0.5422` | `18,806.9` | `9,551,872` (`9.11 MiB`) | `ec2115640ffd9cb4fe9bddc4d7d76359468a5bf7496e5cc6a5f21a33dcf88d11` |
| `2` | `0.3988`, `0.3907`, `0.3850` | `0.3907` | `0.3988` | `25,595.0` | `16,302,080` (`15.55 MiB`) | `ec2115640ffd9cb4fe9bddc4d7d76359468a5bf7496e5cc6a5f21a33dcf88d11` |
| `4` | `0.2692`, `0.2571`, `0.2328` | `0.2571` | `0.2692` | `38,889.9` | `27,181,056` (`25.92 MiB`) | `ec2115640ffd9cb4fe9bddc4d7d76359468a5bf7496e5cc6a5f21a33dcf88d11` |

- **Parallel digest invariance**: `true` — identical SHA-256 across 1, 2, and 4 workers.
- **Scaling efficiency**: 4 workers achieved `2.07x` speedup over 1 worker on 10,000 trials (process startup, block scheduling, and RSS overhead scale modestly with worker count).

## Baseline Suite Wall-Clock Durations (`work/baseline-results/result.json`)

| Check | Seconds | Notes |
|---|---:|---|
| `stress` | `272.960` | 1M events + 1M campaign + matched durable controls |
| `qualify` | `192.074` | Full fmt, clippy, release tests, oracle, grid, 6 digests |
| `extended` | `183.816` | Stateright, Turmoil, SQLite restart, differential, dynamic, mutations |
| `wasm` | `63.044` | `wasm32-unknown-unknown` build + `Chronos-Studio.html` |
| `debug` | `42.291` | Workspace debug tests |
| `porcupine` | `21.912` | 81 histories in Go |
| `studio-ui` | `17.939` | Offline Playwright at 1440 & 390 px |
| `seed-7392` | `8.310` | Paired campaign |
| `seed-20261221` | `6.229` | Paired campaign |
| `pulse` | `3.804` | Custom timer SDK example |
| `dashboard-ui` | `3.316` | Offline Playwright at 1440 & 390 px |
| `pressure` | `2.704` | Timer microbenchmark |
| `tlc` | `2.488` | Java/TLC counter comparison |
| `axum-tests` | `1.942` | Axum integration tests |
| `docs` | `1.932` | `cargo doc --workspace --no-deps --locked` |
| `vscode-routing` | `0.129` | Node routing tests |
| `dashboard` | `0.125` | `ChronosBench.html` generation |

## Limitations

- Measurements are from a single macOS `arm64` host. No Linux x86-64 comparative throughput numbers or head-to-head throughput rankings against Antithesis, FoundationDB, Jepsen, or Coyote are reported.
- Million-event streaming (`validation/million-events.json`) exercises a timer-only workload at queue depth 63 and is not a general distributed I/O throughput benchmark.
