# Release verification • 0.1.0

Environment used for this build: Linux x86-64, Rust 1.88.0, release optimization, Chromium 133 with network disabled, Playwright, Python 3.12. Results are synthetic experiments. macOS and hardware phones were not available. The workflow includes Mac and Linux jobs, but it has not been run on GitHub.

| Gate | Result |
|---|---|
| Checkout projections | Original, reduced, durable and clean match every field in examples/expected.json after projection |
| Scripted windows | 400 per policy. Volatile 50 violations, 350 passes. Durable 400 passes. No inconclusive cases |
| Timing boundary | Worker crash at 10 ms preempts the debit. At 15 ms it still preempts reply preparation. At 16 ms the reply survives |
| Repeats | 100 identical Rust traces for the checkout witness |
| Queue | Second output at 38 ms with volatile policy. One acknowledged output with durable policy |
| Reduction | Four-fault partition case reduces to outage plus partition. Demo cases remove irrelevant third-attempt loss |
| Evidence | Six bundles under validation/demo, expected digests in validation/digests.json. Tests reject altered event data, extra choices and wrong expected rule |
| Browser | 1440 and 390 px layouts, offline execution, stepping, model switch, matrix selection, fault changes and reduction |
| Native vs WebAssembly | Both reduced example pairs match complete records. All 800 timing outcomes agree on status, reason, length and last timestamp |

The 50-case prediction follows from the vulnerable interval. Crash start must occur strictly after 10 ms and at or before 15 ms. Each of those five integer start times has ten tested durations. All end before the retry.

## Microbenchmark

See validation/pulse.csv. One timer model with a single counter executes 10,000 steps, computes state hashes, captures records and compares the result to a prior in-memory trace. On this shared Linux host the median over 20 measured iterations was 156.346 ms and nearest-rank p95 was 384.873 ms. This excludes disk access, cross-process setup, browser rendering and real distributed services. It is a developer measurement, not a production throughput guarantee.

## Open qualification work

Independent developers have not yet completed the planned usability review or production adapter comparison. Full cross-host equivalence, long-running stress, hostile inputs, and benchmark comparisons against Turmoil are not established. The original targets in planning are retained for future research.
