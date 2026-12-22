# Quickstart

Get started with Chronos in under five minutes—either directly in your browser (zero install) or via the native CLI.

## 1. Zero-Install Browser Demo

1. Open `Chronos-Studio.html` directly in a browser (works fully offline).
2. Press **Home** and select **Run branch**. The first delivery shifts by 17 ms after worker recovery, turning the outcome from **violation → pass**.
3. Expand the events and choose **Save regression** to download `chronos-branch.json`.
4. Open `ChronosBench.html` to inspect the offline million-case campaign summary, protocol traces, and external checker comparisons.

## 2. Five-Minute CLI Walkthrough

From the `chronos/` directory after building `./target/release/chronos`:

```sh
C=./target/release/chronos

# Create a starter scenario and generate an offline read-only report
"$C" init
"$C" studio

# Run a deterministic 10,000-trial parallel campaign
# Exit 4 means at least one trial was unresolved (expected with default seed)
"$C" test --jobs 4 --runs 10000 || test $? -eq 4

# Replay and verify the first violating trace, then minimize its faults
"$C" replay runs/campaign/first --verify
"$C" minimize runs/campaign/first --out runs/reduced

# Explore a finite concurrent program with dynamic partial order reduction
"$C" explore examples/protocols/increment-bad.json --dpor || test $? -eq 1
"$C" explore examples/protocols/increment-fixed.json --por --dfs

# Check a read/write register history for linearizability
"$C" history examples/history.json

# Audit a verified bundle against a finite temporal rule
"$C" audit validation/demo/checkout-fixed examples/response.json

# Save and verify a checkpoint snapshot
"$C" snapshot chronos.json --after 1 --out runs/state.json > runs/receipt.json
D=$(python3 -c 'import json; print(json.load(open("runs/receipt.json"))["digest"])')
"$C" resume runs/state.json --model checkout/1 --digest "$D" || test $? -eq 1
```

## 3. Investigate & Reproduce a Partition Failure

```sh
C=./target/release/chronos
"$C" run examples/partition.json --out runs/original || test $? -eq 1
"$C" inspect runs/original
"$C" reduce runs/original --budget 200 --out runs/small
"$C" run runs/small/scenario.json --policy durable --out runs/fixed
"$C" compare runs/small runs/fixed --html runs/comparison.html
"$C" check runs/small/scenario.json --expect at_most_once
```

`check` runs both policies independently and exits `0` only when the volatile control reproduces the expected violation and the durable control passes.

## 4. Reproduce a Saved Studio Branch

```sh
"$C" regress validation/branch.json
```

## Exit Code Cheat Sheet

| Code | Meaning |
|---:|---|
| `0` | Command succeeded (or `replay` matched a real violation exactly) |
| `1` | Violation detected or control check failed |
| `2` | Invalid input / schema / model error |
| `3` | Integrity failure (digest mismatch, corrupt evidence, replay divergence) |
| `4` | Incomplete exploration, budget stop, or unresolved execution |
| `5` | Host or output I/O failure (e.g., output directory already exists) |

Pass `--json` globally to any command for compact machine-readable JSON output.
