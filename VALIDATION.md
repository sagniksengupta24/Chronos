# Chronos 0.3.0 | Engineering assessment

**8.2/10 as a distributed-systems testing tool.** This is a project assessment, not an independent rating. The score is an unweighted mean of the five areas below. The prior release assessment was 7.6. The strongest addition is the path from a deterministic delivery schedule to observed database writes. The largest remaining gap is coverage beyond the small applications and finite models packaged here.

| Work area | Score | Demonstrated | Limitation |
|---|---:|---|---|
| Runtime | 8.5 | Copy-on-write checkpoint branches, persisted snapshots, million-event stream and parallel campaigns | Copies an entire map on mutation. OS thread scheduling requires explicit step boundaries |
| Integration | 7.5 | Real database and transport controls plus worker recovery | Three live paths with a narrow request contract. No automatic instrumentation of arbitrary binaries |
| Algorithms | 8.5 | Dynamic backtracking, vector clocks, temporal checks, register linearizability, bounded protocol pairs | Conservative pruning and small finite models. No proof of soundness for all inputs |
| Benchmarking | 8.0 | Reproduced million-case plan digests, external checker comparisons and mutation controls | Synthetic development fixtures. No independent holdout, comparative throughput rankings or broad historical reproduction |
| Product | 8.5 | Offline topology, dependency trail, branch library, report, CLI, VSIX and CI configuration | No observed editor-host tests, Docker build, hosted CI, macOS tests or independent user trials |

## Measured campaigns

The search generated 1,000 batches of 1,000 plans, with seeds 42 through 1041. Each starts from examples/campaign.json and the volatile model. The matched example regenerates batches, checks all 1,000 ordered row digests and feeds identical faults to both durable implementations. The stress gate repeats the original campaign with a different worker count. A repeated trial is not counted as new coverage.

| Configuration | Confirmed | Duplicate debit | Inconclusive |
|---|---:|---:|---:|
| Volatile, three attempts | 499,472 | 495,306 | 5,222 |
| Durable, three attempts | 994,778 | 0 | 5,222 |
| Durable, four attempts | 1,000,000 | 0 | 0 |

The table represents three million evaluations over one million generated plan instances. Plans can recur across batches. Many generated faults never activate. The corpus is biased toward new behaviors and cannot estimate a production failure probability. The fourth attempt is deliberately late enough to fall outside this generator's failure windows. A longer outage, additional losses, insufficient event budget or short horizon can still prevent confirmation.

Records are in validation/million/campaign.json, validation/million/first and validation/matched.json. They include per-batch counts, input seeds, digests and a first full witness. Recreate individual rows with test --raw. The benchmark does not archive three million complete traces.

A separate timer workload streamed one million transitions in a single run at queue depth 63. It reached the expected final count and reproduced the terminal digest on rerun. See validation/million-events.json. The elapsed time is host-specific. The old performance ratios under validation/v2 describe a different build and should not be presented as 0.3 performance.

## Algorithms and checks

- The primary workspace has 23 passing Rust tests. Two additional research tests exercise thread scheduling and errors. Seven original Python oracle tests and six frozen event digests passed. The 800-cell timing grid retained 50 volatile violations and zero durable violations.
- An independent Python interpreter exhaustively enumerated 16 fixture programs and 200 generated programs. Breadth-first and depth-first Rust checks, each with pruning enabled and disabled, agreed in 864 comparisons. Dynamic backtracking agreed in 216 more. The dynamic suite produced 170 violating and 46 safe verdicts. See validation/differential.json and validation/dynamic.json.
- A separate mutation campaign checked 338 generated variants. The oracle labeled 142 as violating and 196 as safe for the specified property. Dynamic exploration agreed on all 338. Some mutations were equivalent under that property. These are synthetic changes to a small set of known examples, not 142 independent defect classes. See validation/mutations.json.
- Four new broken and corrected pairs cover a Raft term with a restart, two Paxos ballots for one slot, coordinator recovery after a two-phase decision, and delayed writes after a lease transfer. BFS and reduced DFS agreed. The corrected Paxos example explored 1,707 states. The ballot order and participant code are fixed. This is not a full replicated log or complete implementation of those protocols.
- Snapshot restore matched the original trace suffix. A changed snapshot failed digest verification. Three temporal rules were checked against both controls. The register checker agreed with brute-force order enumeration on 81 histories. See validation/acceptance.json.

## Comparisons

| Tool or control | Matched test | Observed outcome |
|---|---|---|
| Stateright 0.30.2 | Two-client lost update and atomic control | Same verdicts. Both recorded 22 and 28 states |
| TLC 1.7.4 | Separately written TLA+ counter | Same verdicts. TLC counted 21 states versus 22 for Chronos on the failing run. Both counted 28 on the control |
| Porcupine 1.1.0 | 81 completed single-register histories | Both accepted 33 and rejected 48 |
| Turmoil 0.6.6 | Four one-key TCP retry configurations | Matched the Chronos model and Tokio/SQLite counts in every case |
| Child process stop | Worker stopped after SQLite commit, before reply | Two persisted rows with the volatile key and one with the durable key |
| Three loopback services | Two waves of eight keys each | 16 writes in every raw control and eight in each protected case |

See validation/comparison.json, tlc.json, porcupine.json and live.json. The comparison programs are supplied. Agreement on these tasks does not establish superiority. No head-to-head results were obtained against Antithesis, FoundationDB, Jepsen or Coyote.

## Reproduction and scope

Use README.md, bench/README.md and integrations/README.md for commands. Tested locally on Linux x86-64 with Rust 1.88, Python 3.12, Chromium 133, Java 21, Go 1.27.5, PostgreSQL 16.2 and Redis 6.2.14. The offline Studio and dashboard tests used 1440 and 390 CSS-pixel widths. The editor extension is packaged, and its command selection was tested with Node. The VS Code host and Docker daemon were unavailable. No public deployment, outside user studies or macOS validation were performed.

Version 0.3 is a candidate for an external pilot. The roadmap still needs independently maintained applications, broad incident reproductions, multi-host fault injection, and independent evaluation. The project includes deterministic evidence explanations, without an AI service or an AI explanation layer. The earlier incident-inspired examples are abstractions. No new external incident discovery is claimed. No public license was selected.
