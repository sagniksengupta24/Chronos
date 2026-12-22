# Technology decisions

Use a Cargo workspace, stable Rust edition 2024 and a local CLI. Start with one core crate and one binary. Adopt the remaining boundaries after the vertical slice. No infrastructure account, GPU, Python ML environment or Docker daemon required.

| Layer | Choice | Purpose and adoption point |
|---|---|---|
| Scheduler | std::collections::BinaryHeap, Reverse, BTreeMap | Ordered events and stable state from day one |
| Data | serde with derive, serde_json | Typed fixtures, strict decoding, canonical evidence |
| Errors | thiserror, anyhow at CLI only | Machine-readable failures with human context |
| Commands | clap with derive | Subcommands and typed argument validation |
| Integrity | blake3 | File and world digests, later incremental profiling |
| Generation | rand_chacha and compatible rand_core | Explicit seeded generator after scripted grid |
| Testing | cargo test, proptest, tempfile, assert_cmd | Properties, isolated outputs, CLI integration |
| Benchmarks | Criterion and a separate scenario runner | Kernel microbenchmarks and full-run distributions |
| Diagnostics | tracing, tracing-subscriber | Optional host diagnostics separate from evidence |
| Viewer v1 | Local HTML, CSS, minimal JavaScript | No dependencies, network or backend |
| Viewer v2 | TypeScript, React, Vite, SVG, Canvas, Playwright | Only once long-trace interactions justify a build step |
| Optional scale | zstd, rusqlite | Compression and derived indexes if profiling supports them |

## Mac setup for the first implementation sprint

Install Xcode command line tools if absent and Rust through rustup. From the extracted directory, create the workspace manifest before adding members. Keep existing design files.

```sh
rustup toolchain install stable --profile minimal --component rustfmt --component clippy
rustc -Vv
cargo -V
python3 tools/test_oracle.py
```

Record the exact successful stable release in rust-toolchain.toml, commit Cargo.lock and run CI with --locked. Select compatible non-prerelease crate versions at bootstrap and audit licenses and transitive dependencies. Avoid guessed version pins in a planning document. Start with serde, serde_json, thiserror and clap. Pull in the rest only with a test that uses each dependency.

## Why these choices

A custom engine gives full control over scheduling IDs, precise record boundaries and the serialized state contract. Turmoil is a strong alternative for Tokio-native code. Run a short comparison before committing to a second adapter. Tokio paused time alone leaves host I/O and arbitrary program state outside the replay contract. A relational database is unnecessary for sequential trace writing. Avoid a separate Node service, message broker, vector database, GPU renderer and LLM in the initial reliability path.
