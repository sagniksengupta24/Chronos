# Chronos 0.3 runtime and evidence contract

## Inputs

Use examples/retry.json, queue.json or partition.json. All fields except routes are required. The schema is chronos.scenario/1. The checkout/1 and queue/1 models handle one logical request and up to three delivery attempts. checkout/2 allows a fourth attempt. The routes/1 model requires a routes array of 1–63 paths, each listing 1–32 named actors. Each path is a separate operation with one millisecond per hop. The names dispatch and root are reserved. A missing delivery prevents completion. An additional output for the same path violates its invariant. Policy is volatile or durable. Request and fault identifiers use ASCII letters, digits, underscore and hyphen, 1–64 bytes. Amount is a positive integer up to one billion. Set the inclusive horizon to 1–86,400,000 ms and max_events to 1–1,000,000. Up to 256 faults with unique IDs are supported.

| Kind | Parameters beyond kind and id | Meaning |
|---|---|---|
| outage | start_ms, end_ms | Ordered crash and restart of worker |
| node_outage | actor, start_ms, end_ms | Crash and restart a named model actor |
| partition | from, to, start_ms, end_ms | Discard arrivals along the directed link in [start,end) |
| drop_ack | attempt | Suppress reply at flush |
| delay | kind_of_message, attempt, extra_ms | Add to network transit time |
| duplicate | kind_of_message, attempt, after_ms | Extra copy scheduled relative to the resolved arrival |

Use receive or ack for checkout network inputs. Queue uses enqueue, deliver and ack. Routes use hop0, hop1 and so on. Their attempt field specifies a one-based path number. Unknown built-in message names fail validation. A valid, unused selector remains in the activity report with count zero. The run command with --strict returns 4 if any selector is inactive, preserving the underlying verdict in the evidence. Outages count at crash, partition drops at arrival, ACK loss at flush, copies and delays at scheduling. Multiple activations can coincide. An activation does not imply the fault changed the outcome. Intervals on one resource must be separated. The outage and partition rules intentionally differ at the boundary. Root outage events are queued before the initial workload. At equal virtual times, insertion order wins. A reply sent before a crash survives. A local timer scheduled by an older worker epoch is cancelled.

## SDK

Implement chronos_core::Model and call run(&scenario, &model) in a Rust binary. See crates/core/examples/pulse.rs for a complete custom model. Register additional models in crates/models/src/lib.rs for CLI use and adapt Studio projections if needed. Models declare actors and one root event. step reads immutable local state and produces ordered writes, timers or messages. Each step consumes a private world. A failed transition discards it. The stream callback may already have received a prefix and its caller must check the final result. A monitor reads the resulting hosts and checks for a violation before another transition. The completion predicate is separate. Empty queues without confirmation and exhausted budgets are inconclusive. IDs start at 1. The BTreeMap queue is sorted by (due time, enqueue ID). Its ordered traversal makes canonical hashing straightforward.

Built-in service models assume reliable local atomic writes. The optional Disk primitive separately supports simulated torn writes. There are no cross-service transactions. The built-in ledger monitor counts durable entry keys rather than checking the worker's deduplication flag. The initial hash and explicit checkpoint fingerprints cover virtual time, serial counter, hosts and ordered queue. Scenario digests separately cover policy and faults. A transition chains the prior digest, ordered input, effects, outcome, activation list, projected state and other record fields. Its post digest uses the compact serde_json struct encoding of Record with post empty, in declared field order. This avoids serializing the whole queue per event. It does not independently hash every hidden state field on each transition. Use strict re-execution for replay. Memory caps include 4,096 queued inputs, 64 effects per step, 1,024 entries per store and 64 MiB of serialized event data for retained traces. The stream callback has a 1 MiB per-record limit and the scenario event bound, without the aggregate retained-trace limit. A limit error never certifies a run as passing.

## Evidence

The implementation format is chronos.bundle/2. See validation/demo/checkout-bad for exact examples. Unlike the early proposed protocol, integers are JSON numbers. Built-in projections fit JavaScript's safe integer range. UTF-8 objects use sorted keys, compact serde_json encoding and LF terminators. Paths are fixed. The manifest is written last in a staging directory and then the directory is renamed. Use a single writer per destination and a trusted filesystem.

- scenario.json holds all resolved faults. The scenario digest covers the complete canonical line.
- events.jsonl records ordered inputs, parent ID, prior actor writer, effects, post-transition state projection, pre/post digests and failure. Prior writer is actor-level context, not a proof of causality.
- choices.jsonl is empty. All randomness currently occurs in the search planner. A run is fully scripted.
- manifest.json binds engine version, lockfile digest, scenario, event stream, terminal transition digest, fault counts and verdict. Reduction provenance includes parent scenario digest and trial log.

Inspection checks the encoding and content digests for this build. Replay also runs the registered model and checks every recorded event, overall count and verdict. Compare requires two verified runs with identical scenarios apart from policy. It aligns time, actor, input kind, attempt and occurrence. Stored evidence is bounded in memory. The old bundle format and lockfile are preserved under validation/v1. Use the matching old executable to replay it. New event digests differ because of the activation field and the transition chain.

## Branches

Use initial and seek to reconstruct a checkpoint after N completed events. A checkpoint owns its queue, stores, counters, configuration and digest context. Rewind by starting at an earlier checkpoint. The native CLI reconstructs from the beginning. Studio caches four-event boundaries separately per policy. A fork can postpone one pending message or timer within the horizon, preserving its event ID. Lifecycle and start roots cannot move. The changed branch binds the edit into its prior digest. A saved regression contains the parent event digest, scenario, checkpoint identity, pending items, hosts, both suffixes, edit and ancestor context of the original last event. Regress reconstructs the experiment and compares every JSON field. The report is unsigned. A trusted copy is required for a regression baseline. Branching cannot undo external side effects.

## Search

The fixed grid spans 0–39 ms starts and durations 1–10 ms. Seeded search uses ChaCha12Rng. outage-v2 draws an unused start and duration pair from 70 × 25 choices. guided-v2 samples a five-field plan consisting of a start, duration, ACK lag of 0–49 ms, delivery copy offset of 0–40 ms and loss mode. Zero lag or offset omits that fault. Loss modes are none, first ACK suppression and two reverse partitions starting at 15 ms and ending at 35 or 65 ms. Every other case attempts mutation of a prior plan that produced a new event, attempt, outcome and failure tuple. Duplicate plans are rejected. Some different plans have identical behavior. Seeded searches require at least 95 ms. This cannot guarantee all retries fit. Preserve resolved rows for reproduction. Exit 4 takes precedence over 1 when a sweep includes incomplete executions.

Reduction removes fault groups and then single faults until a full unsuccessful pass. It keeps the original model, key, limits and violation ID. Candidate order is deterministic. A successful minimal flag means no one remaining deletion preserves the failure. A budget stop retains a partial result. Three identical final executions check stability. No global minimality or exhaustive correctness guarantee is made.

## Finite explorer

This checker has its own input language. Service simulations keep their deterministic tie order. A program maps process names to finite instruction lists and declares all integer registers in initial. Instructions run atomically. A wait map blocks until all equalities hold. A false when condition skips the instruction and advances its program counter. Set assigns a constant or reads a named register. Add applies signed deltas. Both read the previous state, with disjoint destinations. Overflow rejects execution.

Any matching forbidden map, deadlock with unfinished work or failed finish map at termination is a violation. Safe means all reachable states in the supplied finite program were exhausted under the selected strategy. The default is breadth-first. DFS changes traversal order. Exact register and program-counter tuples are merged. With --por an enabled invisible step can run first if it has no write/read or write/write conflict with any remaining action in another process. No process loops. A reduced witness need not be shortest.

Limits include a 1 MiB program, 32 processes, 128 registers, 256 instructions and 100,000 states. The default budget is 50,000 states. Another bound limits the product of visited states and register plus process count to roughly 1.5 million. A budget stop is inconclusive. The explorer does not establish liveness of unbounded protocols.

## 0.3 additions

### Checkpoints and scheduling

The current manifest records engine chronos/0.3.0. All six original 0.2 event digests are unchanged. Older manifests retain the previous version and lockfile and live under validation/v2. Replay an old bundle with its matching engine or regenerate a new one from the scenario.

A checkpoint shares three immutable references on clone. The first change copies the affected full queue or host map. There is no per-page persistence. Serialized checkpoint/1 images include hosts, pending inputs, current virtual time, serial counter, index, accumulated size, digest chain and scenario. Restore checks an independently trusted digest, bounds, actor set and pending identity. It does not prove reachability. Keep the receipt separate and use full bundle verification to validate events. Studio reuses the nearest saved four-event boundary. Pinned branches retain numeric input settings, policy and one intervention in local browser storage, up to 20 items. Browser file-origin storage behavior varies. A downloaded regression includes both suffixes and is the portable record.

The optional lab::Clock converts global milliseconds using a signed skew and positive rate in parts per million. Disk buffers named byte arrays. Sync commits them, fails or writes a prefix with the old suffix. Crash discards unsynced data. These are deterministic SDK primitives, independent of the built-in atomic ledger. The research scheduler controls native threads by issuing one permit per user-defined step and waiting for completion. Use terminating steps with no blocking dependencies on other steps. It does not intercept unmanaged system calls or schedule individual CPU instructions.

### Dynamic interleavings and histories

With --dpor the finite checker uses depth-first backtracking over enabled threads. Read/write sets include guards and copied registers. Conflicting heads, including blocked heads, add their thread to prior backtracking sets or request all earlier enabled choices when the thread was unavailable. Writes visible to the property are conservatively ordered with one another. This variant counts visited prefixes, with no global state merging. Budgets return inconclusive. Witness clocks track program order plus these conservative dependencies. Audit clocks on service traces instead use local order plus message and timer parents.

History accepts an initial signed integer and 1–63 completed register operations. Each has op (read or write), value, start and end. An earlier return strictly before another invocation enforces precedence. Equal endpoints permit overlap. A read must match current state. Search memoizes completed-call masks and register values. A witness is a zero-based operation permutation. An exhausted search without a witness is a violation. A budget stop is inconclusive. Multi-key transactional and pending operations are outside this checker.

Audit first replays a trusted bundle. The always_at_most rule checks a numeric state field after each transition. Eventually requires a recorded value. Response requires a later named event within an inclusive interval from every trigger. One reply may cover several triggers. Use the single-request models for this monitor. Missing triggers yield inconclusive. A truncated trace cannot establish universal success. This is finite trace analysis. Audit caps vector clock reports at 10,000 records.

### Parallel campaigns

The test command partitions 1–1,000,000 trials into consecutive blocks of up to 1,000. The block seed is the base seed plus the block number modulo 2^64. Each block has an independent guided corpus. Distinct plans are enforced inside a block. The digest covers resolved JSON lines in order including fault counts, status, timing and coverage counts. It does not cover every event of every trial. The first violating trace in block order is retained as a full replay bundle. Raw mode also writes the block rows. The campaign is invariant to worker count. Generation can depend on policy, so compare controls by applying the original resolved plans to each policy as in the matched example.
