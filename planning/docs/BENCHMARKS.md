# Experiment design

## Study 1 • Does the model distinguish safe and unsafe timing?

Run python3 tools/grid.py from the repository root. Compare the event simulation with the independent timing window in [SEARCH.md](SEARCH.md). Expected confusion matrix for the two policies combined is 50 true positives, 750 true negatives and zero disagreements, restricted to this finite grid. Reproduce with the Rust model before publishing any Rust result.

## Study 2 • Does reduction help?

Generate at least 30 failing scenarios per model with additional unrelated faults. Compare unchanged input, single-deletion greedy and chunk reduction with equal trial budgets. Report original and final fault counts, median fraction removed, evaluation count, timeout rate, signature preservation and the minimality check. Retain cases where reduction helps little. Keep the two-fault teaching case out of the evaluation set.

## Study 3 • Runtime cost

Benchmark queue-only, model without evidence, full state hashing, full writer and replay separately. Use 1k, 10k and 100k scheduled events across 1, 10 and 100 actors. Separate fixed queue depth from growing queue depth. Run release builds, three warmups and 20 measured trials per configuration. Record median and p95 duration, peak RSS, events per second, bytes per event, machine model, OS, compiler and revision. Report cold and warm reads separately.

Initial engineering goals are 100k simple queue operations per second and a 10k-event full trace replay within five seconds on the developer laptop. These are targets only. Profile serialization and world hashing first if missed. Publish raw CSV and exact commands. Do not compare a queue-only result with another system's full simulation.

## Study 4 • Does it transfer?

Have a second person write a small model using only published SDK docs. Track onboarding time, changes required to core, ambiguous semantics and errors caught. Compare one model against a local implementation with the same scripted inputs. Report unsupported interleavings and implementation differences. Never equate synthetic fault counts with bugs discovered in production.
