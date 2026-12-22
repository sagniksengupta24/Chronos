# Benchmark Methodology

Chronos benchmarks separate deterministic correctness verification, bounded exploration soundness, sealed holdout evaluation, and local runtime throughput/memory measurements.

## Design Principles

1. **Matched inputs across controls**: Policy comparisons (`volatile` vs `durable`, `checkout/1` vs `checkout/2`) execute over identical resolved fault schedules (`examples/paired.rs`, `validation/matched.json`).
2. **Independent oracles**: Finite explorer verdicts are cross-checked against an independent exhaustive Python interpreter (`differential.py`, `dynamic.py`, `holdout_eval.py`) and external tools (TLC 1.7.4, Stateright 0.30.2, Porcupine 1.1.0).
3. **Worker-count invariance**: Parallel campaign benchmarks (`work/bench-runtime.json`) verify identical SHA-256 campaign digests across 1, 2, and 4 workers (`ec2115640ffd9cb4fe9bddc4d7d76359468a5bf7496e5cc6a5f21a33dcf88d11`).
4. **Honest labeling & separation of concerns**: Synthetic development fixtures, simplified incident analogues, live integration analogues, and catalog-only historical references are labeled separately. No production failure probability is inferred from fault-biased search campaigns.
5. **Repeated trials with RSS capture**: Runtime latency and throughput use 3 trials per configuration reporting raw values, median, p95, and peak resident set size (`max_rss_bytes`).

## Million-Case Campaign Protocol

- Generator seeds: `42..=1041` (1,000 batches × 1,000 plans = 1,000,000 plan instances).
- Base scenario: `examples/campaign.json` evaluated against three configurations (volatile 3-attempt, durable 3-attempt, durable 4-attempt) = 3,000,000 evaluations.
- Note: Plans can recur across batches, and many generated faults never activate. The fourth attempt is deliberately late enough to fall outside the generator's failure windows (`VALIDATION.md`).

## Sealed Holdout Protocol (`work/holdout-dpor.json`, `work/holdout-bfs.json`)

- Seed: `20261222`
- Corpus: 240 deduplicated unseen programs (120 labeled violating, 120 labeled safe, 0 duplicates excluded)
- Labeling: independent exhaustive Python interpreter oracle
- Budget: 50,000 states per program
- Reported metrics: TP, TN, FP, FN, inconclusive fraction, sensitivity, false positive rate, precision, and Wilson 95% confidence intervals.

## External Baseline Artifacts

| Artifact | Purpose |
|---|---|
| `work/baseline-results/result.json` | Full 18-check baseline `mac_checks.py` run on macOS `arm64` with SHA-256 logs |
| `work/bench-runtime.json` | `check` latency and 10,000-trial campaign throughput/RSS across 1/2/4 workers |
| `work/holdout-dpor.json` | 240-program sealed holdout evaluation under `--dpor` |
| `work/holdout-bfs.json` | 240-program sealed holdout evaluation under BFS |
| `work/live-partial.json` | Live loopback service run (`axum_http_sqlite` verified; PG/Redis blocked) |
| `validation/differential.json`, `dynamic.json`, `mutations.json` | Frozen 0.3.0 differential, dynamic, and mutation suites |
| `validation/tlc.json`, `porcupine.json`, `comparison.json` | Frozen external comparator outputs |

> [!NOTE]
> The archived performance ratios under `validation/v2` describe an older build and are **not** presented as current 0.3/0.4 performance.
