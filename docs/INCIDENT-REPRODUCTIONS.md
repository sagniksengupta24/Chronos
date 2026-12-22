# Incident Reproductions Catalog

Chronos ships a catalog of **25** public historical distributed-systems correctness failures with primary references in [`bench/incidents.json`](../bench/incidents.json). Fidelity labels strictly distinguish what is actually reproduced vs simplified vs catalog-only. None are claimed as original discoveries.

## Fidelity Breakdown

| Fidelity Label | Count | Meaning |
|---|---:|---|
| `simplified_analogue` | `5` | Captures the core retry/queue/partition/fanout/disk-tear mechanism in a small model or lab primitive |
| `modeled_abstraction` | `9` | Bounded finite concurrent program modeling the protocol invariant |
| `live_integration_analogue` | `2` | Loopback service wrapper with raw vs idempotent database control (PG/Redis live execution **blocked** in `work/live-partial.json`) |
| `live_crash_recovery` | `1` | Child process kill between SQLite commit and reply (`research/src/bin/compare.rs`) |
| `catalog_reference_only` | `8` | Primary reference cataloged; **no executable fixture yet** (`chronos_artifact: null`) |

## Full 25-Incident Catalog (`bench/incidents.json`)

| ID | System / Pattern | Invariant | Fidelity | Chronos Artifact | Control |
|---|---|---|---|---|---|
| `INC-01` | Payment Retry / Stripe-style Idempotency | `at_most_once` | `simplified_analogue` | `examples/retry.json` | `policy=durable` |
| `INC-02` | At-Least-Once Queue Lease Expiry | `unique_output` | `simplified_analogue` | `examples/queue.json` | `policy=durable` |
| `INC-03` | Asymmetric Network Partition Retry | `at_most_once` | `simplified_analogue` | `examples/partition.json` | `policy=durable` |
| `INC-04` | Raft Vote Persistence Across Crash | `election_safety` | `modeled_abstraction` | `examples/consensus/raft-election-bad.json` | `examples/consensus/raft-election-fixed.json` |
| `INC-05` | Single-Decree Paxos Value Adoption | `agreement` | `modeled_abstraction` | `examples/consensus/paxos-slot-bad.json` | `examples/consensus/paxos-slot-fixed.json` |
| `INC-06` | Two-Phase Commit Coordinator Recovery | `decision_durability` | `modeled_abstraction` | `examples/consensus/two-phase-recovery-bad.json` | `examples/consensus/two-phase-recovery-fixed.json` |
| `INC-07` | Lease Expiry & Stale Writer Fencing | `fencing_safety` | `modeled_abstraction` | `examples/consensus/lease-fencing-bad.json` | `examples/consensus/lease-fencing-fixed.json` |
| `INC-08` | Lost Update Read-Modify-Write Race | `no_lost_update` | `modeled_abstraction` | `examples/protocols/increment-bad.json` | `examples/protocols/increment-fixed.json` |
| `INC-09` | Snapshot Isolation Write Skew | `serializability` | `modeled_abstraction` | `examples/protocols/write-skew-bad.json` | `examples/protocols/write-skew-fixed.json` |
| `INC-10` | Split-Brain Dual Leader Write | `single_leader` | `modeled_abstraction` | `examples/protocols/split-bad.json` | `examples/protocols/split-fixed.json` |
| `INC-11` | Stale Cache Invalidation Race | `cache_coherence` | `modeled_abstraction` | `examples/protocols/cache-bad.json` | `examples/protocols/cache-fixed.json` |
| `INC-12` | Multi-Hop Message Fanout Duplicate | `duplicate_output_1` | `simplified_analogue` | `examples/routes.json` | `policy=durable` |
| `INC-13` | PostgreSQL Unkeyed Retry Duplicate | `at_most_once` | `live_integration_analogue` | `integrations/live.py` | `ON CONFLICT DO NOTHING` (live **blocked**) |
| `INC-14` | Redis List Append Duplicate Delivery | `at_most_once` | `live_integration_analogue` | `integrations/live.py` | `SADD set membership` (live **blocked**) |
| `INC-15` | SQLite Commit-Before-Reply Process Kill | `at_most_once` | `live_crash_recovery` | `research/src/bin/compare.rs` | durable dedup key |
| `INC-16` | etcd v3.4.3 Watch/Lease Regression | `linearizability` | `catalog_reference_only` | — | planned external fixture |
| `INC-17` | ZooKeeper 3.4.x Zab Recovery Issue | `prefix_consistency` | `catalog_reference_only` | — | planned external fixture |
| `INC-18` | MongoDB 3.6.4 Causal/Snapshot Issue | `snapshot_monotonicity` | `catalog_reference_only` | — | planned external fixture |
| `INC-19` | Kafka EOS Producer Fencing | `zombie_fencing` | `catalog_reference_only` | — | planned external fixture |
| `INC-20` | Consul 1.9 Stale Read Under Partition | `linearizable_read` | `catalog_reference_only` | — | planned external fixture |
| `INC-21` | RabbitMQ 3.8 Mirrored Queue Loss | `acknowledged_durability` | `catalog_reference_only` | — | planned external fixture |
| `INC-22` | CockroachDB Clock Skew Read Anomaly | `external_consistency` | `catalog_reference_only` | — | planned external fixture |
| `INC-23` | Amazon S3/Dynamo Sloppy Quorum Divergence | `read_after_write` | `catalog_reference_only` | — | planned external fixture |
| `INC-24` | FoundationDB Simulation Disk Tear | `storage_integrity` | `simplified_analogue` | `crates/core/src/lab.rs` | `Flush::Normal` atomic sync |
| `INC-25` | Chubby Lock Service Lease Renewal Pause | `mutual_exclusion` | `modeled_abstraction` | `examples/protocols/lease-bad.json` | `examples/protocols/lease-fixed.json` |

> [!NOTE]
> An automated `bench/incident_runner.py` audit script is being added on the `@apps` branch to execute every runnable fixture and record results in `work/next/incidents-results.json`.
