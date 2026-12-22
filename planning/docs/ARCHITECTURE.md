# System architecture

CHRONOS has three boundaries. An author supplies trusted model code. A synchronous engine owns every simulated effect. A reader consumes immutable evidence. The reader cannot change a run.

```mermaid
flowchart TD
  A[Scenario and model] --> B[Validator and planner]
  B --> C[Run coordinator]
  C --> D[Event queue and clock]
  D --> E[Actor transition]
  E --> F[Effect validation and commit]
  F --> G[Invariant monitor]
  G --> H[Trace writer]
  G -->|Continue| D
  H --> I[Verifier and comparator]
  I --> J[Offline Studio]
  I --> K[Reducer]
  K -->|Candidate scenario| C
```

## Ownership

| Module | Owns | Must never depend on |
|---|---|---|
| types | IDs, versions, commands, verdicts, portable DTOs | filesystem, CLI |
| core | world, queue, epoch counters, transition protocol, resource limits | web framework, OS time, network sockets |
| models | business state transitions and independent assertions | queue internals, host I/O |
| evidence | canonical encoding, reader, digests, diff, fixtures | UI state, wall time as input |
| search | generation, candidate order, failure matching, reduction budget | direct writes to model state |
| CLI | argument parsing, file I/O, exit status, orchestration | hidden business logic |
| Studio | projection of validated events and differences | model execution |

## Data movement

The coordinator compiles a validated scenario into an initial world, ordered roots and a budget. Each step returns an owned record through an injected sink. A file sink streams records. An in-memory sink supports unit tests. A comparing sink checks each step against a reader and stops at the first difference. Sink failure aborts publication.

A sealed run directory is immutable. A reducer creates new child runs with a reference to the original. Studio reads a derived projection with stable actor labels and a compact state summary. Full trace verification stays in the CLI. No local server is required for the first release.

## State and cost

Keep integer time, compact IDs, sorted maps for observable state, a priority queue for future events and append-only records on disk. Initial scheduling costs O(log Q) per insertion or extraction for Q pending entries. Invariant checking, hashing and state copying have separate costs. Begin with clone-and-commit for small worlds. Profile before adding copy-on-write structures or incremental hashes.

## Scaling choices

First scale by splitting independent seeds across workers. Derive each job from the root seed and explicit job index. Return results in ascending job index and choose the lowest failing index after all smaller jobs complete. A worker crash is an infrastructure error. Never race to publish the fastest failure. Consider parallel event execution only after a separate design proves equivalence.

## Alternative pathway

If user interviews show that rewriting applications blocks adoption, prototype an adapter around Turmoil using its host model. Preserve the evidence reader, invariant vocabulary and comparator. Mark adapter traces with a distinct engine ID. Do not promise event-for-event agreement between runtimes.
