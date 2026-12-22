# Fault generation and reduction

## Implement in this order

1. Script explicit faults from JSON. The original checkout case requires no random draw.
2. Enumerate a finite grid of one outage with starts 0–39 ms and durations 1–10 ms. Run all 400 schedules for both policies. Include the clean case separately. Use the 100 ms horizon.
3. Introduce combinations and generated link delays using a pinned ChaCha12Rng with a 32-byte seed. Record the raw generation algorithm version, decision label, draw ordinal, allowed range and selected value. Materialize faults before running the model. Always preserve the resolved input.
4. Add broader coverage-guided search only after the fixed grid baseline and a stable state abstraction exist.

## Independent analytic check

For that grid the first debit commits only if the worker is online at 10 ms. A crash after that commit and no later than the 15 ms flush invalidates its timer. Fault roots win same-time ties. A crash at 10 ms preempts the debit. A crash at 15 ms preempts the flush. Starts 11, 12, 13, 14 and 15 each have ten eligible durations and the worker is always back by the retry at 50 ms. Expect exactly 50 violating schedules under the volatile policy and zero under durable. Every run should drain or violate within 100 ms. These counts apply only to this grid.

## Reduction

The test predicate is the same model revision, invariant ID, logical request key and violation category. The first bad index and wall duration may change. Never compare by exception string alone.

- Keep the workload, limit policy and model fixed. Remove fault groups as atomic units. One outage always includes its restart.
- Try removing halves, then smaller contiguous chunks in stable order, restarting on success. Finish with repeated single deletions until no one deletion preserves the predicate.
- Reject invalid inputs and inconclusive runs. Abort on infrastructure errors or unstable results. Re-run accepted output three times before promotion.
- Cache by canonical candidate plus engine, model, checks and budget identity. Record all trials, verdicts and costs.
- Stop after 200 candidate executions by default. Mark partial if exhausted. Only claim one-deletion minimality after the final full pass. No global optimum claim.
- Optional second stage shrinks durations and delays while preserving the predicate. Keep these edits separate from fault removal.

A trial that removes a choice site must regenerate a fresh recorded run from its explicit candidate plan. Strict replay is only for unchanged inputs. The teaching script performs one greedy pass for its two-fault fixture.
