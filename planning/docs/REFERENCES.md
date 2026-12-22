# Primary sources and design implications

- [FoundationDB simulation testing](https://github.com/apple/foundationdb/blob/main/documentation/sphinx/source/testing.rst) describes deterministic execution of a distributed system in a single process. Its integration with application code illustrates why a modeling boundary matters.
- [Turmoil](https://github.com/tokio-rs/turmoil) is the closest Rust comparison. Its simulation and failure facilities are prior art. Benchmark the integration cost before claiming differentiation.
- [Tokio paused time](https://docs.rs/tokio/latest/tokio/time/fn.pause.html) documents virtual time and its runtime requirement. Controlling time is one part of the reproducibility contract.
- [Rust BinaryHeap](https://doc.rust-lang.org/std/collections/struct.BinaryHeap.html) explains the max-heap default. Reverse the complete scheduling key for earliest-first behavior.
- [rand_chacha](https://docs.rs/rand_chacha/latest/rand_chacha/) and [StdRng](https://docs.rs/rand/latest/rand/rngs/struct.StdRng.html) explain portability differences. Store choices even with a named reproducible generator.
- [The Debugging Book on delta debugging](https://www.debuggingbook.org/html/DeltaDebugger.html) gives the basis for shrinking a failure-inducing input. Preserve a precise predicate and disclose the reduction budget.

The architecture, milestones, interface contracts, fixture and performance targets here are proposals for CHRONOS. None of the sources certify this implementation or its results.
