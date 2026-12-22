# ADR 0001 • Own the model scheduler

Status — proposed for the first release. Revisit after the queue worker and an adapter experiment.

## Decision

Build a small, single-threaded discrete-event kernel with explicit actions. Model service behavior through pure transitions. Use Turmoil as the comparison candidate for Tokio application integration. Defer whole-process replay.

## Alternatives

| Approach | Benefit | Cost |
|---|---|---|
| Custom kernel | Fully specified step ordering, serializable events and testable state | Authors model their services and may introduce drift |
| Turmoil-first | Existing deterministic host and network support | Need to prove we can observe the exact transition and state details required for comparison |
| Real containers with fault injection | Can run existing binaries | OS schedules and ordinary I/O complicate exact replay |

## Revisit test

Time-box a two-day experiment after the first regression. Port a tiny asynchronous echo-and-retry service using Turmoil. Compare lines of adapter code, ability to capture event causes, replay equality over 100 repeats and time to integrate. Choose a first-class adapter if it removes substantial author work and preserves the claimed evidence. Narrow the supported semantics if it cannot. Publish a comparison even if the custom core loses.
