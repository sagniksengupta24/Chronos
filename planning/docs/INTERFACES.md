# Proposed SDK and CLI

These are design targets. The Python commands in the root README are the available executable interface today.

## Rust boundary

```rust
pub trait Model {
    type State: Clone + serde::Serialize;
    type Input: Clone + serde::Serialize;
    fn step(&self, ctx: &View<'_>, state: &mut Self::State,
            input: Self::Input) -> Result<Vec<Effect<Self::Input>>, ModelError>;
}
pub trait Monitor<W> {
    fn violations(&self, world: &W) -> Vec<Violation>;
    fn complete(&self, world: &W) -> bool;
}
```

The runtime stages a copy of the destination actor state. View exposes time, actor ID, incarnation and a read-only local durable store. Effects include Send, SetTimer and CommitBatch. Validate and commit state and effects together. Monitor receives read-only world access including a ledger history independent of the model flags. Register models in a compiled binary. No dynamic plugin loading from run files.

## Target commands

```sh
chronos run examples/retry.json --out runs/bad
chronos inspect runs/bad
chronos replay runs/bad --verify
chronos reduce runs/bad --budget 200 --out runs/small
chronos run runs/small/scenario.json --policy durable --out runs/fixed
chronos compare runs/small runs/fixed --html runs/comparison.html
chronos sweep examples/retry.json --grid checkout-v1 --out runs/grid
```

Persist resolved overrides before execution. Sweep replaces the fixture faults with the grid. For automation add --json with exactly one summary object on stdout, human diagnostics on stderr and a stable summary version. A run summary requires status, reason, run path, event count, terminal time, first violation or null and evidence digest. Never log source payloads by default.

| Exit | Meaning |
|---:|---|
| 0 | Run passed or requested inspection, reduction, comparison or verification succeeded |
| 1 | Run violated a check or sweep found at least one violation |
| 2 | Invalid configuration, unknown model or incompatible version |
| 3 | Integrity error or replay divergence |
| 4 | Inconclusive run or incomplete reduction |
| 5 | I/O, internal or model runtime error |

For a sweep prioritize errors over inconclusive over violations over pass. Keep counts for all categories. A regression test must assert the exact failure signature of its negative control. An unrelated exit 1 is insufficient.
