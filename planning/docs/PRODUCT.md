# Product brief • 0.1

## User and job

A backend engineer sees a rare duplicate side effect after a retry. Logs show two commits. They need a short scenario they can attach to a pull request, a mechanism explaining the duplicate, and a test guarding the fix. A maintainer on another laptop should reproduce the same sequence without access to the original environment.

## Central workflow

1. Express a small service state machine against a synchronous Rust interface. Reuse pure production business logic where possible.
2. Supply a workload, fault candidates, checks and a bounded search budget.
3. Run locally. Record the precise failure signature and earliest bad transition.
4. Remove irrelevant faults. Preserve a readable candidate history, including rejected reductions.
5. Compare the same external schedule against a corrected implementation. Commit the reduced scenario and both expected outcomes.
6. Run the regression in CI. Share a self-contained visual report with sanitized synthetic data.

## Contract and limits

Version 0.1 covers one process, one thread per run, message-passing actors, virtual time, directed links, atomic simulated writes and crash/restart. One model may represent several services. One run has one totally ordered history. Independent runs may execute concurrently after equivalence tests exist.

An actor is a logical service instance. An invariant is a rule checked after each transition, such as at most one debit per request. A witness is a recorded run that violates a rule. A passing run says the supplied checks held on that schedule. It does not prove correctness on other schedules.

Explicit exclusions include arbitrary unmodified binaries, real HTTP interception, OS process checkpoints, CPU memory races, arbitrary thread scheduling, full database semantics, cluster orchestration and AI diagnosis. Rewind is reconstructed state. Recorded events cannot undo actual side effects.

## Release gates

| User outcome | Evidence |
|---|---|
| Understand one failure in under two minutes | Five unfamiliar developers try the offline report. At least four identify the lost key and retry without coaching |
| Reproduce on another machine | Equal canonical event stream on macOS ARM64 and Linux x86-64 with the same model and toolchain inputs |
| Prevent recurrence | Broken control fails at the intended invariant, fixed control completes with one confirmed debit |
| Generalize beyond the example | A second independently written queue worker model runs unchanged against the public SDK |
| Explain limitations | Release notes list unmodeled behavior, unsupported versions, finite search bounds and inconclusive runs |

The main risk is modeling drift. Pair at least one adapter with contract tests against a local service implementation before claiming applicability to that service. Publish every discrepancy.
