# Chronos 0.9.0-rc.1

See [release and validation notes](docs/RC09.md) for the current qualification procedure, compatibility and limits. The engine and frozen bundle identity remain 0.3.0.

**Find a duplicate side effect. Reduce the schedule. Replay both implementations.**

A local Rust simulator for small distributed service models, with a native CLI, an embeddable model trait and an offline WebAssembly lab. It ships with checkout, queue and multi-hop delivery models, a separate finite interleaving checker and a live SQLite retry experiment. See [release evidence](VALIDATION.md) for measured results and limits.

**Fast demonstration** · Open Chronos-Studio.html, press Home and choose **Run branch**. The first delivery now arrives 17 ms later, after the worker recovers. Expand the events and choose **Save regression**. Use the CLI command `chronos regress chronos-branch.json` to reproduce the branch from the downloaded file.

## What's new in 0.3

Open **ChronosBench.html** for a fully offline view of the million-case comparison. Drag the slider to inspect a batch, open Protocol traces to see a counterexample and use Comparisons to review the database checks. The data comes from the packaged validation records. Open **Chronos-Studio.html** for live simulation. Click a service to step through its events. Pin a branch to the local library or download the full regression to verify it elsewhere.

The CLI now includes parallel test campaigns, persisted checkpoints, temporal checks, a read/write history checker and a dynamic interleaving search. The Rust SDK adds copy-on-write stores and queues, clock drift, simulated file failure and a cooperative thread runner. The additional live adapters use a separate workspace. Read [VALIDATION.md](VALIDATION.md) for exactly what ran, including the open qualification work.

### Five-minute native walkthrough

Run these commands from the extracted chronos directory with Rust 1.88.0, Python 3.10+ and a native C toolchain. The first build requires Cargo dependency downloads. On macOS use Xcode Command Line Tools and rustup. This ZIP contains source and both built offline interfaces. The Rust binaries are built locally.

```sh
cargo build --locked --release -p chronos-cli
C=./target/release/chronos
"$C" init
"$C" studio
"$C" test --jobs 4 --runs 10000 || test $? -eq 4
"$C" replay runs/campaign/first --verify
"$C" minimize runs/campaign/first --out runs/reduced
"$C" explore examples/protocols/increment-bad.json --dpor || test $? -eq 1
"$C" history examples/history.json
"$C" audit validation/demo/checkout-fixed examples/response.json
"$C" snapshot chronos.json --after 1 --out runs/state.json > runs/receipt.json
D=$(python3 -c 'import json; print(json.load(open("runs/receipt.json"))["digest"])')
"$C" resume runs/state.json --model checkout/1 --digest "$D" || test $? -eq 1
```

Open Studio.html to view the generated read-only report. Chronos refuses existing outputs. Test generates new fault schedules from the model and limits in chronos.json. Its default seed deliberately includes incomplete runs. The test exit is 4 when any run is unresolved, even if another found a violation. Use --raw to save all resolved rows. For small SDK examples, see crates/core/examples and research/src/scheduler.rs.

### Optional integrations

- [Run the live database and HTTP tests](integrations/README.md). These use temporary loopback services and disposable data.
- [Run the independent benchmarks](bench/README.md). Instructions include the model-checker and linearizability comparisons.
- [Use the editor commands](vscode/README.md). The extension requires a separately built CLI.
- Build a CLI container with `docker build -t chronos-local .` and run the self-check with `docker run --rm --network none chronos-local`. The default image user can read the examples. For writable artifacts, mount a fresh output directory and run with its owner's UID and GID. Container execution is pending verification.

## Start here

Open **Chronos-Studio.html** in a browser. No server, install, account or network connection is required. Download the HTML file first if your preview blocks scripts. All data is synthetic.

1. At 50 ms the volatile worker has committed two 700-unit debits. Select **Durable** and advance to 80 ms to see the confirmed single debit.
2. Open **Fault lab**, enable **Drop first acknowledgement** and choose **Run both**. Choose **Minimize failure**. One of the two faults is unnecessary.
3. Set crash time to 16 ms and disable the drop. The first reply has already left the worker. Run again to see the difference.
4. Explore **Timing matrix**. Every cell reruns its schedule locally. Switch the model to queue to see a broker reissue a lease.
5. Download the resolved scenario and give it to the native CLI. The viewer compares policies over the same fault schedule. The time axis is spaced by event for readability.

## Build the native CLI on macOS or Linux

Use rustup with the pinned Rust 1.88.0 toolchain, a C compiler and Python 3.10+. On Mac install the Xcode command line tools if missing. First build downloads Cargo dependencies. Run from this directory.

```sh
cargo build --release --locked
./target/release/chronos demo --out runs/demo
./target/release/chronos replay runs/demo/checkout-bad --verify
./target/release/chronos check examples/retry.json --expect at_most_once
```

The demo writes six bundles plus a read-only offline Studio report. Output paths must be new. On a Mac, open the report with `open runs/demo/Studio.html`. For live simulations use the standalone HTML at the root.

## Investigate a new incident

```sh
C=./target/release/chronos
# The first command deliberately returns 1 for a detected violation.
"$C" run examples/partition.json --out runs/original || test $? -eq 1
"$C" inspect runs/original
"$C" reduce runs/original --budget 200 --out runs/small
"$C" run runs/small/scenario.json --policy durable --out runs/fixed
"$C" compare runs/small runs/fixed --html runs/comparison.html
"$C" check runs/small/scenario.json --expect at_most_once
```

The partition example has four faults. The dropped reply and worker restart suffice. Delaying and duplicating the retry are unnecessary. Preserve the reduced scenario and `check` command as a regression. Check independently runs both policies. It succeeds only when the expected violation occurs and the durable control passes.

## Rewind and reproduce

Run from the repository root after building. Each command accepts paths relative to the current directory.

```sh
C=./target/release/chronos
mkdir -p runs
"$C" fork validation/demo/checkout-bad --after 1 --event 4 --delay-ms 17 --out runs/branch.json
"$C" regress runs/branch.json
"$C" check examples/routes.json --expect duplicate_output_1
"$C" run examples/retry.json --strict --out runs/unused || test $? -eq 4
```

The last command intentionally fails the coverage gate. The third-attempt loss never fires. Inspect the activity map to see which faults ran. The packaged `validation/branch.json` also works directly with `regress`. Use a fresh output name each time.

## Explore concurrent programs

```sh
C=./target/release/chronos
"$C" explore examples/protocols/increment-bad.json || test $? -eq 1
"$C" explore examples/protocols/increment-fixed.json --por --dfs
"$C" explore examples/protocols/lease-bad.json --budget 1 || test $? -eq 4
```

The first command reports a lost update and the exact sequence of thread actions. The second checks the atomic version. The last demonstrates a budget stop. Edit the JSON directly to add a finite model. Read [the semantics](PROTOCOL.md) before interpreting a safe result.

## Search

```sh
C=./target/release/chronos
"$C" sweep examples/retry.json --grid checkout-v1 --out runs/grid || test $? -eq 1
"$C" sweep examples/queue.json --seed 42 --runs 500 --out runs/sample || test $? -eq 1
"$C" replay runs/grid/first --verify
"$C" sweep examples/campaign.json --seed 42 --guided --runs 10000 --out runs/mixed || test $? -eq 4
cargo run --release --locked --example paired
```

A sweep replaces the supplied faults. Single-outage search samples up to 1,750 plans without replacement. Guided search mixes outages, acknowledgement delays, copies, loss and partitions. Its corpus depends on observed outcomes. To compare policies on identical inputs use the paired example. It runs 10,000 plans against three configurations and prints the first unresolved case. Supply a different seed after `--` to try another campaign. It preserves the base input, resolved timing table, summary and first witness when one exists. Use --json for compact CLI responses. Exit 0 means command success, 1 a violating run or failed control, 2 invalid input, 3 invalid evidence or divergence, 4 incomplete exploration or unresolved execution, and 5 host/output failure. A replay of a real violation exits 0 when it matches exactly.

## Verify and rebuild

```sh
python3 tools/qualify.py
# Extended tests use real loopback sockets and terminate a dedicated test worker
python3 tools/extended.py
rustup target add wasm32-unknown-unknown
python3 tools/studio.py
# Optional browser regression suite in a virtual environment
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tools/browser_test.py
# A separate timer-only SDK example and microbenchmark
cargo run --release --locked --example pulse
cargo run --release --locked --example pressure
```

The qualification script verifies formatting, Clippy, the Rust suite, Python tests, timing grid and six reference digests. The browser test accepts CHROMIUM=/path/to/chromium and works offline after installation. The CI workflow runs qualification on Linux and macOS. Actual release measurements are recorded in [VALIDATION.md](VALIDATION.md).

## Code map

| Location | Function |
|---|---|
| crates/core | Ordered scheduler, validation, local state, effect protocol, monitor interface |
| crates/models | Two checkout versions, queue, concurrent service paths |
| crates/search | Grid, guided schedules, reduction, finite interleaving explorer |
| crates/evidence | File publication, BLAKE3 digests, reader and strict re-execution |
| crates/cli | Commands, exit codes and integration tests |
| crates/web | WebAssembly interface to the same Rust models and reducer |
| studio/index.html | HTML template populated by the CLI and tools/studio.py |
| research | Isolated Cargo workspace with Turmoil, Stateright, a reusable Tokio handler and a SQLite restart harness |
| validation/demo | Six sample bundles and a static report |
| planning | Archived design documents. Paths and estimates inside refer to the original blueprint |

See [PROTOCOL.md](PROTOCOL.md) for supported semantics, [SECURITY.md](SECURITY.md) for trust boundaries and [planning/docs/REFERENCES.md](planning/docs/REFERENCES.md) for prior art. Benchmark scripts, the live service wrappers and the VS Code extension are under bench, integrations and vscode. The original blueprint is a proposal. Current release behavior is described in the root documents.

## Scope

Use this release for explicit service models. It cannot record arbitrary running binaries, restore OS processes, or verify a production payment system. There is no remote service or AI dependency. Exploration is bounded. Snapshots restore modeled state. Arbitrary application adapters, distributed workers and field validation remain future work. The research crate uses a single logical request and local test processes. It has its own lockfile and downloads additional crates on first use. Choose a license and disclosure contact before public distribution.

## Matched recovery (0.8)

The test command preserves the exact historic guided campaign and its original outcomes; use the new command to compare the same schedules without changing any fault or budget:

    chronos recover examples/campaign.json --runs 1000000 --jobs 4 --out runs/recovery
    # exit 1 is expected: original and retry-only variants violate at-most-once.
    python3 tools/recovery_gate.py --verify --out runs/recovery

The three variants report separately: checkout/1 volatile (3 attempts), checkout/2 volatile (4 attempts), and checkout/2 durable (4 attempts). A fourth attempt alone reveals all 5,222 hidden duplicate commits. The durable four-attempt repair passes all one million matched schedules. No unknown is relabeled as safe. Tight horizons and event limits remain honestly inconclusive. See docs/RC08.md.

## Replicated fleet and challenge protocol (0.9)

Run a fault-tolerant campaign coordinator with actual worker processes, durable SQLite leases, restart-safe idempotency and independent replica comparison. See [Fleet](docs/FLEET.md). Execute its local failure gate:

    python3 tools/fleet_gate.py --out runs/fleet-evidence

A candidate-bound commit/reveal evaluation workflow supports an independent challenger who retains the seed and nonce until the candidate is frozen. See [Challenge](docs/CHALLENGE.md). Local rehearsals do not constitute independent evaluation.
