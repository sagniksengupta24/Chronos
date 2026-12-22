# CLI & Evidence API Reference

This reference documents the `chronos` CLI contract (`crates/cli/src/main.rs`) and evidence bundle format (`chronos.bundle/2`).

## Global Flags

- `--json` — emit compact JSON responses suitable for scripting and CI.
- `--version` — print engine version (`0.3.0`, preserved for `chronos.bundle/2` replay compatibility).
- `--help` — show subcommand usage.

## Subcommands

| Command | Arguments & Key Flags | Purpose |
|---|---|---|
| `init` | `[file=chronos.json]` | Write a starter `chronos.scenario/1` JSON file. |
| `run` | `<scenario> --out <dir> [--policy volatile\|durable] [--strict]` | Execute a registered model and publish a `chronos.bundle/2` directory. `--strict` exits `4` if any fault selector is inactive. |
| `inspect` | `<directory>` | Verify canonical encoding, identity, and BLAKE3 digest chain without re-executing the model. |
| `replay` | `<directory> [--verify]` | Re-execute the saved run against the registered model and verify every event, count, and verdict. Verification is always enabled. |
| `reduce` (alias: `minimize`) | `<directory> --out <dir> [--budget 200]` | Remove fault groups then single faults while preserving the violation ID and key. |
| `sweep` | `<scenario> --out <dir> [--policy ...] [--grid checkout-v1 \| --seed <u64> [--guided]] [--runs 100]` | Run the 400-case timing grid or a seeded sample (up to 1,750 single-outage plans or guided 5-field plans). |
| `test` | `[file=chronos.json] [--runs 10000] [--jobs 4] [--seed 42] [--out runs/campaign] [--raw]` | Run deterministic 1,000-case guided shards across CPU workers. Worker-count invariant. |
| `compare` | `<left> <right> --html <file>` | Generate a portable offline Studio comparison HTML for two verified policy runs with identical faults. |
| `check` | `<scenario> --expect <rule>` | CI regression gate: verifies the volatile run hits `<rule>` and the durable control passes. |
| `fork` | `<directory> --after <n> --event <id> --delay-ms <ms> --out <file>` | Fork verified execution after `n` transitions, postponing one pending message or timer. |
| `regress` | `<file>` | Regenerate a saved branch experiment and assert exact JSON equality. |
| `snapshot` | `<file> --after <n> --out <file>` | Save a full `checkpoint/1` state snapshot after `n` events and emit its receipt JSON with digest. |
| `resume` | `<file> --digest <hex> --model <name>` | Restore a checkpoint image verified against an independently supplied digest. |
| `studio` | `[file=chronos.json] [--out Studio.html]` | Generate a two-policy offline timeline report for a scenario. |
| `explore` | `<program> [--budget 50000] [--bfs\|--dfs] [--por] [--dpor]` | Exhaustively explore a finite concurrent program. `--dpor` conflicts with `--dfs` and `--por`. |
| `history` | `<file> [--budget 100000]` | Check a completed single-register read/write history (1–63 ops) for linearizability. |
| `audit` | `<directory> <rule>` | Replay a verified bundle and evaluate a finite temporal rule (`always_at_most`, `eventually`, `response`) with vector clocks. |
| `demo` | `[--out runs/demo]` | Generate `checkout` and `queue` pairs, timing grid, and offline `Studio.html`. |

> [!NOTE]
> Additional `0.5.0-rc.1` CLI subcommands (`doctor`, `explain`, `benchmark`) are in active development on the `@runtime` branch; consult `chronos --help` after rebuilding for availability.

## Scenario Schema (`chronos.scenario/1`)

Required fields (except `routes`, required only for `routes/1`):

- `model`: `checkout/1`, `checkout/2`, `queue/1`, or `routes/1`
- `policy`: `volatile` or `durable`
- `request_id`: ASCII `[A-Za-z0-9_-]`, 1–64 bytes
- `amount`: positive integer `<= 1,000,000,000`
- `horizon_ms`: `1..=86,400,000`
- `max_events`: `1..=1,000,000`
- `faults`: up to 256 unique-ID fault objects (`outage`, `node_outage`, `partition`, `drop_ack`, `delay`, `duplicate`)

See [PROTOCOL.md](../PROTOCOL.md) for exact fault semantics and boundary rules.

## Evidence Bundle Format (`chronos.bundle/2`)

Every published bundle directory contains four files written via atomic staging rename (refuses existing output paths):

1. `scenario.json` — canonical compact JSON line of resolved scenario and faults.
2. `events.jsonl` — newline-delimited canonical event records with `parent`, prior actor writer, effects, projected state, `pre`/`post` BLAKE3 digests, and fault activations.
3. `choices.jsonl` — empty (all randomness lives in the search planner).
4. `manifest.json` — written last; binds engine version, lockfile digest, scenario digest, event stream digest, terminal transition digest, fault counts, verdict, and reduction provenance.

## Exit Codes

| Code | Name | Meaning |
|---:|---|---|
| `0` | Success | Command succeeded (for `replay`, exact match even if trace is a violation) |
| `1` | Violation | Detected invariant violation or failed control |
| `2` | Invalid | Invalid input, schema violation, unknown model, or bad flags |
| `3` | Integrity | Digest mismatch, invalid encoding, corrupt manifest, or replay divergence |
| `4` | Incomplete | Budget exhausted, unresolved execution, or inactive `--strict` fault selector |
| `5` | Internal | Host or I/O error (e.g., destination already exists) |
