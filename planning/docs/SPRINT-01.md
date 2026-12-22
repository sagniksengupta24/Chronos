# Sprint 01 • deliver the first trusted failure

Budget 30–40 hours. Work in the extracted repository. The base kit has no Rust workspace yet. Run the Python reference first.

| Ticket | Hours | Deliverable | Verification |
|---|---:|---|---|
| C01 | 2 | Capture toolchain and initialize two workspace members | Locked clean build |
| C02 | 4 | Strict checkout input decoder and typed IDs | Reject invalid fixtures |
| C03 | 4 | Queue, virtual time and limits | Tie, overflow and zero-delay tests |
| C04 | 5 | Host status, epoch and scheduled messages | Crash before and after flush |
| C05 | 5 | Checkout transition model, independent debit monitor | Exact expected states at 10 and 50 ms |
| C06 | 4 | CLI run, JSON result, error mapping | Broken returns 1, fixed returns 0 |
| C07 | 4 | Four-fixture parity and grid integration tests | All 800 grid cases match |
| C08 | 3 | CI and clean checkout reproduction instructions | A fresh checkout can reproduce without editing paths |
| C09 | 3 | Review code and document deviations | Explain every fixture discrepancy |

## Bootstrap

Create a root Cargo.toml with the following content on a fresh checkout. Preserve any existing workspace and adapt it if already initialized.

```toml
[workspace]
resolver = "3"
members = ["crates/chronos-core", "crates/chronos-cli"]
```

```sh
cargo new --lib --vcs none crates/chronos-core
cargo new --bin --vcs none crates/chronos-cli
cargo add -p chronos-core serde --features derive
cargo add -p chronos-core serde_json thiserror
cargo add -p chronos-cli --path crates/chronos-core
cargo add -p chronos-cli clap --features derive
cargo add -p chronos-cli serde_json
cargo generate-lockfile
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
```

Cargo may warn while the second member is absent. Name the CLI binary chronos using a [[bin]] target pointing at src/main.rs. Capture the compiler release and set the exact toolchain as described in STACK.md. Keep the Python reference independent. Hardcoding fixture timestamps or scenario names inside the engine is a failed sprint.

## Acceptance review

From a fresh directory, run the checkout example, inspect both debits, rerun the corrected policy and verify one acknowledgement. Move the crash by one millisecond across the flush boundary. Explain why the outcome changes. Attach test output, unresolved risks and the exact revision to the sprint summary. Do not label the Python projection as a Rust benchmark.
