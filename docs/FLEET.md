# Replicated campaign fleet

The coordinator binds exclusively to IPv4 loopback and persists jobs, lease ownership, attempt counts, raw receipts and a transactionally recorded event journal in SQLite WAL with FULL synchronous mode. A per-worker random bearer token authenticates requests and a candidate release, scenario digest, binary digest and salted host identifier pin worker identity for that run. There are exactly two replica tasks per seed; distinct logical workers must finish them, and both canonical campaign receipts must match. No receipt or seed divergence is silently resolved. Host identifiers are self-reported and do not prove distinct physical machines.

## Run

From the source directory, build the CLI with cargo build --release --locked -p chronos-cli. Use a private directory outside the source tree for the fleet DB and configs.

    python3 tools/fleet.py init ../my-fleet --seeds 32 --runs 2000 --workers 4 --lease 30
    python3 tools/fleet.py serve ../my-fleet/fleet.sqlite --port 8765

In four terminals run, replacing worker-0 with worker-1, worker-2, worker-3 for the other terminals:

    python3 tools/fleet.py worker ../my-fleet/worker-0.json --port 8765

Export only the non-secret report from a separate terminal:

    python3 tools/fleet.py report ../my-fleet/fleet.sqlite --out ../fleet-report.json

Report exit codes: 0 complete and all replicas agree; 4 incomplete; 1 divergent. A successful fleet report means deterministic replica agreement, not that modeled scenarios all passed: each campaign retains all pass, violation and inconclusive counts. Worker lease length must exceed expected single task duration; expired receipts are rejected and re-executed. Coordinator restart invalidates only in-flight leases; committed receipts remain idempotently retrievable. Do not run two coordinators on the same database; the OS lock enforces this. The worker retries temporary transport failure. Maximum 128 seeds, 10,000 runs per seed and 32 workers.

## Two physical hosts

Run the coordinator on a trusted machine with SSH access from the other host. Transfer only one config per authorized remote worker securely, and the same source archive. In a separate terminal on that host establish an SSH local port forward to the coordinator's 127.0.0.1:8765 (for example, local port 8766). Use the locally built native chronos executable and run the worker with --port 8766. Never expose the raw HTTP service on an untrusted network. Tokens are stored in mode-0600 configs; do not commit or upload them, DB files, or lock files. Report JSON contains no token or lease credentials. An encrypted tunnel and trusted operator are required, not just self-reported host names. This implementation is not a Byzantine or adversarial-client consensus protocol. It lacks TLS termination, automatic coordinator failover, dynamic worker enrollment and heartbeats; a too-short deadline causes safe reexecution rather than a false completion.

The local fault gate kills workers and the coordinator at actual process boundaries, confirms expiry and reassignment, restarts after a durable commit, reconnects across transport loss, rejects stale/foreign and conflicting receipts, tests duplicate submission, detects divergent replicas, and compares each committed campaign with a direct local rerun. Report verification reconstructs counts and checks journal accounting. The separate matched 2/4-worker benchmark executes 64,000 unique plans twice per run. Both are single-host evidence until an independent multi-host experiment is executed.
