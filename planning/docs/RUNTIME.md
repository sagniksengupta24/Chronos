# Runtime contract • engine 1

## Ordering

Virtual time is unsigned 64-bit integer milliseconds starting at zero. A timer schedules at now plus delay with checked arithmetic. Allocate IDs from 1 at enqueue, including root events. Order by (due_ms, enqueue_id) ascending. In Rust use BinaryHeap with Reverse on the key and an ID-indexed payload map, or implement total ordering on a wrapper. Payload cannot break ties. Never reuse IDs.

Install fault roots in scenario array order, start then end for each interval, then workload roots in input order. Each transition emits an ordered vector. Allocate IDs in vector order. At the same timestamp a new zero-delay event follows all existing events for that timestamp. Event ID is not the execution index. Persist both. Positive event limits bound zero-delay loops.

## Step algorithm

1. If no pending event remains, evaluate completion. If the next due time exceeds the inclusive horizon or the event budget is exhausted with work pending, finish inconclusive.
2. Pop the smallest key. Advance time directly. Capture the pre-state digest and input provenance.
3. Dispatch host fault, timer or message. A rejected or stale input still produces a record. The model sees only current virtual time, actor-local state, allowed durable reads and the input.
4. Stage local state and effect vector. Validate limits, destinations, IDs, clock arithmetic and epoch rules. Reject the entire transition on invalid effects. A model panic is a run error.
5. Commit staged changes and enqueue effects in order. Check all safety predicates in stable ID order, capture all failures, select the first as primary. Write the record including the violating transition.
6. Stop on first violating transition. Otherwise repeat. At drain require a positive model-specific completion predicate. No confirmation means inconclusive unless a separately declared deadline rule has been violated.

## Failure semantics

| Input | Rule |
|---|---|
| Crash | Set offline, increment incarnation, discard volatile state, retain committed durable entries |
| Restart | Set online, construct new local state from durable data. No implicit retries |
| Local timer | Capture owner incarnation at scheduling. Ignore with a trace record if stale or offline |
| Message | Once emitted, independent of sender lifetime. Deliver to current recipient incarnation if online at arrival |
| Partition | Directed half-open interval [start,end). Test at arrival. Drop once without buffering |
| Delay | Resolve once at send. Materialize exact integer delay in the plan or choice log |
| Duplicate | Emit distinct delivery IDs with the same logical request key and a common parent |
| Durable transaction | Commit all writes together within one local transition. No partial or cross-service atomicity |

Partition membership is a pure interval lookup independent of marker order. Outages instead use ordered events. Reject overlapping or adjacent outages on one actor in v1. Reject ambiguous duplicate selectors. Disallow scheduling into the past.

## Deterministic boundary

No floats in canonical state, randomized collection iteration, host clocks, ambient random sources, ambient environment reads or background runtime callbacks. Bound strings, map sizes, fan-out, payload bytes and pending queue length. Use fixed-width wire types. A comparison includes every future-relevant field including pending events, next ID, timer epochs, active faults and random choice cursor. Sort queue entries by key when serializing.

A trusted Rust trait cannot enforce purity by itself. Use dependency review, differential replay, repeated tests and explicit adapter conformance checks. Keep orchestration outside core. Production clocks and network bindings belong in a separate application.
