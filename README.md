# Chronos

**Find the failure. Shrink it. Replay the fix.**

Chronos is a deterministic test lab for distributed service models. Give it a small model, a fault schedule, and an invariant. When an invariant breaks, Chronos can reduce the schedule to a smaller counterexample and save a bundle that re-executes the same trace.

[**Open Chronos Studio**](https://sagniksengupta24.github.io/Chronos/Chronos-Studio.html) · [Explore the benchmarks](https://sagniksengupta24.github.io/Chronos/ChronosBench.html) · [Read the 0.9 release notes](docs/RC09.md)

[![Chronos Studio shows a single order producing two debits under an in-memory deduplication policy, with the decisive event selected in the timeline.](docs/media/chronos-studio.png)](https://sagniksengupta24.github.io/Chronos/Chronos-Studio.html)

## Try it in one minute

1. Open **Chronos Studio**. The checkout trace shows a worker committing a debit, restarting before the client gets confirmation, and processing the retry as a second debit.
2. Compare **In memory** with **Durable** on the same schedule. Once the trace finishes, the durable policy has committed one debit.
3. Press **Home**, choose **Run branch**, then **Save regression**. Studio runs the same Rust models in WebAssembly and exports the experiment for native replay.

## Make the failure a regression

Build the CLI from a source checkout with [Rust 1.88](https://www.rust-lang.org/tools/install) and a C toolchain. Run these commands from the repository root.

```sh
cargo build --release --locked -p chronos-cli
chronos=./target/release/chronos
run_dir=$(mktemp -d)

"$chronos" run examples/partition.json --out "$run_dir/original" || test "$?" -eq 1
"$chronos" reduce "$run_dir/original" --out "$run_dir/reduced"
"$chronos" replay "$run_dir/reduced" --verify
"$chronos" check "$run_dir/reduced/scenario.json" --expect at_most_once
```

The example starts with four faults. The reducer retains the worker-to-client partition and worker outage. Verification re-executes the reduced trace. The final check succeeds when the volatile policy violates `at_most_once` and the durable control passes.

## Choose a workflow

| If you need to… | Start here |
| --- | --- |
| Find a fault schedule and carry it into CI | `chronos test`, `reduce`, and `check`. Use `snapshot` and `fork` to investigate alternate outcomes. |
| Check a bounded protocol | `chronos explore` for guarded programs, with examples for Raft, Paxos, and lease fencing. See the [protocol semantics](PROTOCOL.md). |
| Check a recorded history or trace | `chronos history` for register linearizability and `chronos audit` for finite temporal properties. |
| Compare recovery policies on identical inputs | `chronos recover` compares three-attempt, four-attempt, and durable-deduplication configurations. See the [recovery design](docs/RC08.md). |
| Replicate seeded campaigns across workers | The [0.9 fleet](docs/FLEET.md) uses durable SQLite leases and compares two replica receipts per seed. Its qualification kills and restarts real local processes. |

## What has been verified

- Linux x86-64 and macOS ARM64 hosted runners matched **six frozen traces**, a saved branch, and **two campaigns** at one, two, and four workers.
- In the recorded **one-million-plan** checkout campaign, the volatile policy produced 495,306 duplicate debits. Durable deduplication eliminated duplicates. With three attempts, 5,222 schedules still lacked confirmation. The four-attempt control completed all plans within the tested fault windows.
- Local service tests cover PostgreSQL, gRPC/Redis, and HTTP/SQLite. The replicated fleet passed 16 crash, restart, and integrity checks in the local gate.

[Hosted verification](https://github.com/sagniksengupta24/Chronos/actions/runs/51161187848) · [Benchmark methodology](docs/BENCHMARK-METHODOLOGY.md) · [Independent evaluation procedure](docs/CHALLENGE.md)

Chronos tests explicit service models and bounded concurrent programs. Live adapters exercise selected real service contracts. Physical multi-host fleet behavior and independent developer adoption remain open validation work. The project is at **0.9.0-rc.1** and retains the **0.3.0** engine identity for frozen bundle compatibility.

[Installation](docs/INSTALLATION.md) · [Rust SDK](docs/SDK-GUIDE.md) · [VS Code](vscode/README.md) · [Trust model](SECURITY.md)
