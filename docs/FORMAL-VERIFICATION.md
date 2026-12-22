# Formal Verification & Finite Explorer Semantics

Chronos includes a bounded finite-state interleaving explorer (`chronos explore`), a single-register linearizability checker (`chronos history`), and a finite temporal auditor (`chronos audit`).

## Finite Interleaving Explorer (`chronos explore`)

Programs map process names to finite lists of atomic instructions over signed integer registers initialized in `initial`.

- **Instructions**: `wait` blocks until all register equalities hold; a false `when` guard skips the instruction and advances its PC; `set` assigns a constant or register copy; `add` applies signed deltas (overflow rejects execution).
- **Failure conditions**: matching `forbidden` map, deadlock with unfinished work, or failed `finish` map at termination.
- **Traversal modes**:
  - **BFS** (default): merges exact `(registers, pc)` tuples.
  - **DFS** (`--dfs`): depth-first traversal with exact state merging.
  - **POR** (`--por`): executes an enabled invisible step first when it has no write/read or write/write conflict with any remaining action in another process.
  - **DPOR** (`--dpor`): depth-first dynamic partial order reduction tracking read/write sets (including guards and copied registers) and conservatively ordering property-visible writes. No global state merging; counts visited prefixes.
- **Limits**: 1 MiB program, 32 processes, 128 registers, 256 instructions, default 50,000 states (hard cap 100,000), and state × (regs + procs) ≈ 1.5M. Exhausting a budget returns exit `4` (`inconclusive`), never `safe`.

## Register Linearizability Checker (`chronos history`)

- Checks completed single-register read/write histories with `1–63` operations and an initial signed integer.
- Strict real-time precedence holds when an earlier return precedes another invocation; equal endpoints allow overlap.
- Memoizes `(completed_mask, register_value)` pairs and outputs a zero-based linearization witness when accepted.
- Agreed with brute-force permutation enumeration and Porcupine 1.1.0 across all **81** benchmark histories (`33` accepted, `48` rejected; `validation/porcupine.json`).

## Temporal Auditor (`chronos audit`)

Evaluates finite traces after strict replay (`ev::verify`):

- `always_at_most`: numeric state field remains at or below threshold after every transition.
- `eventually`: recorded value appears in trace.
- `response`: every trigger event has a later named event within an inclusive interval. Missing triggers return `inconclusive`.
- Vector clocks track actor-local order plus message/timer parents (capped at 10,000 records).

## Bounded Protocol Pairs (`examples/consensus/`)

Four broken/fixed protocol model pairs are included and verified (`VALIDATION.md`, `SCORECARD.md`):

1. **Raft election** (`raft-election-bad.json` / `raft-election-fixed.json`): vote persistence across restart for one term.
2. **Single-decree Paxos** (`paxos-slot-bad.json` / `paxos-slot-fixed.json`): two ballots for one slot (fixed run explored 1,707 states).
3. **Two-Phase Commit recovery** (`two-phase-recovery-bad.json` / `two-phase-recovery-fixed.json`): coordinator recovery after decision.
4. **Lease fencing** (`lease-fencing-bad.json` / `lease-fencing-fixed.json`): delayed stale writer after lease transfer.

> [!IMPORTANT]
> These are **bounded finite models** with fixed ballot order and simplified participant code—not complete replicated-log implementations or proofs of liveness for unbounded executions.

## External Model-Checker Agreement

| Tool | Matched Task | Verified Result |
|---|---|---|
| **Stateright 0.30.2** | Two-client lost update & atomic control | Same verdicts; 22 states (bad) / 28 states (fixed) |
| **TLC 1.7.4** | Separately written TLA+ counter | Same verdicts; TLC 21 vs Chronos 22 states (bad); both 28 (fixed) |
| **Porcupine 1.1.0** | 81 completed single-register histories | 81/81 match (33 accepted, 48 rejected) |
| **Turmoil 0.6.6** | Four one-key TCP retry configurations | Matched Chronos model & Tokio/SQLite counts in all 4 cases |

All four comparator checks passed natively on macOS `arm64` in `work/baseline-results/result.json` (`extended`, `tlc`, `porcupine`). Expanded v2 protocol pairs and a ≥1,000-program `holdout_v2` corpus are being generated separately on the `@formal` branch.
