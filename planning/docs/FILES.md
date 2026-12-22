# Repository map

Paths below are planned production files, except where marked supplied. Start compact. Each row lists the test or artifact that earns a new component.

| Path | Responsibility | First proof |
|---|---|---|
| Cargo.toml, Cargo.lock, rust-toolchain.toml | Workspace, resolved dependency graph, compiler | Clean locked build |
| crates/chronos-core/src/lib.rs | Public IDs, effects, model interface | Integration test imports only public API |
| crates/chronos-core/src/queue.rs | Integer time, total ordering and budgets | Ties, overflow and zero-delay loop |
| crates/chronos-core/src/world.rs | Hosts, network, store, epochs | Crash versus in-flight reply |
| crates/chronos-core/src/engine.rs | Step, commit, checks and event sink | Four reference projections match |
| crates/chronos-cli/src/main.rs | Initial binary and argument dispatch | Exit contract |
| crates/chronos-cli/src/checkout.rs | First model, later move to models crate | Duplicate debit detected |
| crates/chronos-types/src/lib.rs | Extract shared types once evidence needs them | No dependency cycle |
| crates/chronos-models/src/{checkout,queue_worker}.rs | Independent examples | Both use same runtime |
| crates/chronos-evidence/src/{canonical,writer,reader,diff}.rs | Encoding, integrity and replay | First changed field identified |
| crates/chronos-search/src/{grid,generate,reduce}.rs | Fault plans and shrinking | 400 schedules per policy |
| crates/chronos-cli/tests/cli.rs | End-to-end contract | Check stdout, stderr, exit and output |
| crates/chronos-core/benches/queue.rs | Scaling experiments | Raw timing artifact |
| studio/src/{Timeline,Inspector,Compare}.tsx | Optional larger UI | Browser keyboard and large trace tests |
| .github/workflows/{ci,bench}.yml | Pull request gates and scheduled measurements | Cross-host digest comparison |
| examples/retry.json, examples/expected.json | Supplied inputs and teaching projections | Python test suite |
| tools/oracle.py, tools/test_oracle.py | Supplied reference and tests | Runs with Python standard library |
| Chronos-Replay.html | Supplied teaching viewer | Embedded fixture comparison |

Planned dependency direction is CLI → models, search, evidence and core. Models and search depend on core. Core and evidence share types. Inject the sink interface into core to avoid core → evidence. Keep the reducer evaluator behind a callback so search need not parse run directories.

Before external publication choose a license, check the project name, add CHANGELOG.md for actual milestones, publish a minimal working quickstart and attach versioned examples. Do not populate a repository with empty planned files.
