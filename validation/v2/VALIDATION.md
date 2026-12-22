# Chronos 0.2.0 | Release assessment

**Engineering judgment — 7.6/10 for a general distributed-systems testing tool.** The prior assessment was 5.2. This is a local research release. Its strongest workflow is handing another developer an offline failure, a small counterfactual and a command to reproduce both. The largest remaining gap is proving that behavior in a production application matches its model.

## Five work areas

| Area | Delivered and exercised | Remaining gap | Score |
|---|---|---|---:|
| Runtime and fault controls | In-place execution, streamed records, fault counts, named outages, 63 concurrent paths maximum | In-memory event queue, bounded traces and one scheduler thread | 8.5 |
| Search | Explicit state merging, BFS, DFS, conservative partial-order reduction and guided campaigns | Finite register programs and timed service runs use separate semantics | 8 |
| Application integration | Generic asynchronous handler, real TCP, file SQLite, a real child restart and a simulated TCP control | One request type. Application code must adopt the interfaces. No automatic process capture | 6.5 |
| Debugging | Checkpoint restore, forked timelines, dependency context, browser export and native regression verification | One pending-event delay per experiment. No multi-edit branch tree or external state restoration | 8.5 |
| Independent evidence | Python checks, two open-source comparisons, raw timings and reproducible commands | Small comparison scope. No independent users, field evidence, or verified multi-host parity | 6.5 |

The overall score is the unweighted mean. It is subjective. A 9.8 would require independent reviewers to reproduce failures in external applications, larger matched benchmark suites, more protocol coverage, cross-platform release evidence and sustained reliability measurements. Successful self-tests alone cannot establish superiority.

## Findings and repair cycles

1. The earlier engine copied and serialized pending state on every event. The new transition history avoids both operations. Full model-state fingerprints are available at checkpoints. Protocol v2 carries activation evidence and a different digest contract. The v1 references remain in validation/v1.
2. A 100 ms horizon missed later timeouts in mixed campaigns. The fixed grid and versioned checkout/1 model remain unchanged. Compound search is explicit, preserves incomplete results and uses a 180 ms example.
3. Three attempts still left some schedules unconfirmed. The first stored example loses acknowledgements in a partition and the worker misses the third delivery during an outage. The separate checkout/2 model allows one additional retry. The test for a shorter horizon still requires an inconclusive result.
4. Strict mode catches a configured loss that never fires. Additional tests reject unknown selectors, immutable roots, invalid time edits and changed branch reports. Browser-exported reports must exactly equal the native fixture and pass native re-execution.
5. Repeated browser startup under concurrent compilation exceeded a three-second navigation timeout. Page loading has a separate 30-second allowance. Interaction checks retain the three-second limit. The embedded module now decodes into a preallocated array. No cold-start latency guarantee is claimed.

## Matched fault campaigns

The paired example fixes 10,000 distinct plans per seed, generated using the volatile checkout model. Each is then applied unchanged to two durable models. All configurations use the same 180 ms horizon. The extra retry can succeed because these generated outages and partitions are bounded and end before the last attempt. It is not a general availability guarantee.

| Seed | Volatile passes | Duplicate debit violations | Volatile unresolved | Durable v1 passes | Durable v1 unresolved | Durable v2 passes |
|---:|---:|---:|---:|---:|---:|---:|
| 42 | 4,928 | 5,007 | 65 | 9,935 | 65 | 10,000 |
| 7392 | 4,930 | 4,993 | 77 | 9,923 | 77 | 10,000 |
| 20261221 | 4,917 | 4,998 | 85 | 9,915 | 85 | 10,000 |
| Total | 14,775 | 14,998 | 227 | 29,773 | 227 | 30,000 |

No duplicate debit was observed under either durable policy. These are 90,000 executions. Plans can recur across seeds. Some faults never activate, often because a run stops at a violation. For seed 42, 5,295 plans had at least one unused fault and there were 9,793 distinct active fault subsets including parameters. This is guided bug finding. Frequencies cannot be interpreted as production failure probabilities.

See validation/paired*.json for ordered plan digests, unused faults, corpus size and a full unresolved example per seed. Run the following from the root.

```sh
for seed in 42 7392 20261221
do
  cargo run --locked --release --example paired -- "$seed"
done
```

## Independent implementations and comparisons

- 20 Rust tests and seven Python teaching-model tests. The two-policy grid has 800 executions. Volatile checkout violates in 50 cells and durable checkout passes all 400. The vulnerable start times are 11 through 15 ms inclusive. The independent Python model checks the same window.
- A second Python implementation enumerates interleavings recursively without merging or pruning. The 16 fixtures and 200 generated programs produced 46 safe and 170 violating verdicts. Rust agreed in all 864 comparisons across both traversal orders with pruning on and off. The checker detected all eight deliberately broken examples and accepted their eight bounded controls. The corpus is small and synthetic. See validation/differential.json.
- Stateright 0.30.2 and Chronos both detected a lost update in a two-client counter and accepted the atomic control. Both reported 22 states on the broken version and 28 on the fixed version under BFS. These are matched verdicts on one model family.
- Turmoil 0.6.6 virtual TCP, Tokio loopback TCP with SQLite and the Chronos model agreed on four one-key retry cases. In the virtual and in-process tests the first reply is discarded and a restart resets a cache. A separate controller kills its own child after a committed SQLite transaction and before the reply, then starts a fresh process against the same database. The volatile case persisted two rows, the durable case one. The harness reads the database independently. See validation/comparison.json.
- The split example abstracts partition and promotion from [GitHub's October 2018 incident review](https://github.blog/news-insights/company-news/oct21-post-incident-analysis/). The lease model illustrates a failover hazard explained in [Redis distributed locks](https://redis.io/docs/latest/develop/clients/patterns/distributed-locks/). These are teaching reductions. No claim of exact incident reconstruction, full consensus verification or discovery of a previously unknown defect is made.

## Microbenchmark

One timer actor, 2,000 transitions, a warm-up, nine timed runs per initial queue depth, full trace capture and an equality assertion against a previous trace. Units below are median elapsed milliseconds on the same shared Linux x86-64 host. Release optimization, Rust 1.88.0. Raw rows give depth, event count and microseconds in validation/pressure-01.txt and pressure-02.txt. The older driver is archived in validation/v1/pressure.rs. Use it with the 0.1 source.

| Initial timers | 0.1 | 0.2 | Ratio |
|---:|---:|---:|---:|
| 1 | 21.264 | 7.708 | 2.76× |
| 8 | 50.502 | 7.279 | 6.94× |
| 63 | 342.755 | 8.023 | 42.72× |

This measures the combined effect of the execution and digest changes. Version 0.1 hashed the entire state after each event. Version 0.2 hashes the transition and projection. Host load varied. The measurements exclude storage, browser rendering, application networking and competitor throughput.

## Reproduction scope

Run tools/qualify.py followed by tools/extended.py and tools/browser_test.py as described in README.md. The extended suite checks all six packaged bundles, the branch, the finite oracle, seed 42 and the research harness. The browser test covers offline Chromium at 1440 and 390 CSS pixels, both demo pairs, 800 grid outcomes, navigation, reduction and exported branch replay. Mobile viewport tests are emulation. macOS, Safari, physical phones, independent user trials, production deployment and GitHub-hosted CI have not been verified. No license has been selected for distribution.
