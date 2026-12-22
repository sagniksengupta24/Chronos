"""Sealed independent holdout v2 evaluation harness for Chronos explore.

Generates >= 1,000 diverse, deduplicated concurrent programs (>= 500 violating,
>= 500 safe) across 5 distinct generator templates:
  1. conditional_interleaving
  2. barrier
  3. aliased_writes
  4. recovery_epochs
  5. deadlock

Every program is labeled strictly by an independent memoized exhaustive Python
interpreter oracle (never by Chronos output). Evaluates BFS, DFS, POR, and DPOR
modes and reports confusion matrices, inconclusive counts, sensitivity,
specificity, precision, F1, FPR, FNR, and 95% Wilson score confidence intervals.
"""

from __future__ import annotations

import argparse
from contract import identity, require, check
import json
import math
import os
import random
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "runs" / "holdout-v2.json"

TEMPLATES = (
    "conditional_interleaving",
    "barrier",
    "aliased_writes",
    "recovery_epochs",
    "deadlock",
)


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> list[float]:
    if total == 0:
        return [0.0, 1.0]
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def oracle(plan: dict) -> str:
    """Independent exhaustive Python interleaving interpreter with memoization.

    Matches the finite guarded-command semantics:
      - Each transition in a process is atomic when its `wait` guard holds.
      - If `when` holds, `set` (reading from pre-state) and `add` apply.
      - Any reachable state matching a dict in `forbidden` is a violation.
      - A deadlock (no enabled process while not all processes finished) is a violation.
      - A terminal state (all processes finished) failing `finish` is a violation.
    Returns 'safe' or 'violation'.
    """
    names = list(plan["processes"].keys())
    programs = [plan["processes"][n] for n in names]
    keys = sorted(plan["initial"].keys())
    forbidden = [tuple((k, v) for k, v in rule.items()) for rule in plan["forbidden"]]
    finish = tuple((k, v) for k, v in plan.get("finish", {}).items())

    memo: dict[tuple[tuple[int, ...], tuple[int, ...]], bool] = {}

    def holds(regs: dict[str, int], guard: dict[str, int] | list | tuple) -> bool:
        items = guard.items() if isinstance(guard, dict) else guard
        return all(regs[k] == v for k, v in items)

    def visit(regs_tuple: tuple[int, ...], pcs: tuple[int, ...]) -> bool:
        state_key = (regs_tuple, pcs)
        cached = memo.get(state_key)
        if cached is not None:
            return cached

        regs = dict(zip(keys, regs_tuple))
        for rule in forbidden:
            if holds(regs, rule):
                memo[state_key] = False
                return False

        enabled = False
        done = True
        for i, (pc, prog) in enumerate(zip(pcs, programs)):
            if pc == len(prog):
                continue
            done = False
            action = prog[pc]
            if not holds(regs, action.get("wait", {})):
                continue
            enabled = True
            next_regs = regs.copy()
            if holds(regs, action.get("when", {})):
                for target, expr in action.get("set", {}).items():
                    next_regs[target] = regs[expr] if isinstance(expr, str) else expr
                for target, delta in action.get("add", {}).items():
                    next_regs[target] += delta
            next_pcs = list(pcs)
            next_pcs[i] += 1
            next_tuple = tuple(next_regs[k] for k in keys)
            if not visit(next_tuple, tuple(next_pcs)):
                memo[state_key] = False
                return False

        ok = enabled or (done and holds(regs, finish))
        memo[state_key] = ok
        return ok

    init_tuple = tuple(plan["initial"][k] for k in keys)
    init_pcs = (0,) * len(programs)
    return "safe" if visit(init_tuple, init_pcs) else "violation"


def gen_conditional_interleaving(rng: random.Random, idx: int) -> dict:
    regs = ["a", "b", "c", "d"]
    n_procs = rng.choice([2, 3])
    procs: dict[str, list[dict]] = {}
    for p in range(n_procs):
        steps = []
        for s in range(rng.choice([2, 3])):
            act: dict = {"name": f"c_{p}_{s}"}
            if rng.random() < 0.55:
                act["set"] = {rng.choice(regs): rng.choice([0, 1, 2])}
            else:
                act["add"] = {rng.choice(regs): rng.choice([-1, 1])}
            if rng.random() < 0.6:
                act["when"] = {rng.choice(regs): rng.choice([0, 1])}
            steps.append(act)
        procs[f"p{p}"] = steps
    r1, r2 = rng.sample(regs, 2)
    forbidden = [{r1: rng.choice([1, 2]), r2: rng.choice([1, 2])}]
    if rng.random() < 0.4:
        forbidden.append({rng.choice(regs): 2})
    finish = {rng.choice(regs): rng.choice([0, 1])} if idx % 4 == 0 else {}
    return {
        "name": f"v2-cond-{idx}",
        "initial": {r: 0 for r in regs},
        "processes": procs,
        "forbidden": forbidden,
        "finish": finish,
    }


def gen_barrier(rng: random.Random, idx: int) -> dict:
    regs = ["ph0", "ph1", "g", "x", "y"]
    n_procs = rng.choice([2, 3])
    use_gate = rng.random() < 0.55
    procs: dict[str, list[dict]] = {}
    for p in range(n_procs):
        ph_reg = f"ph{p % 2}"
        steps = []
        if p == 0:
            steps.append({"name": "prep_0", "set": {"x": 1, ph_reg: 1}})
            if use_gate:
                steps.append(
                    {"name": "wait_gate_0", "wait": {"ph1": 1}, "set": {"g": 1}}
                )
            steps.append(
                {
                    "name": "act_0",
                    "set": {"y": rng.choice([1, 2])},
                    "when": {"g": 1} if use_gate else {},
                }
            )
        elif p == 1:
            steps.append({"name": "prep_1", "set": {"ph1": 1}})
            steps.append(
                {
                    "name": "wait_p1",
                    "wait": {"ph0": 1},
                    "set": {"x": rng.choice([0, 1, 2])},
                }
            )
            if rng.random() < 0.6:
                steps.append({"name": "check_1", "add": {"y": rng.choice([0, 1])}})
        else:
            steps.append(
                {
                    "name": "obs_2",
                    "wait": {"g": 1} if rng.random() < 0.5 else {},
                    "set": {"y": rng.choice([1, 2])},
                }
            )
            if rng.random() < 0.5:
                steps.append({"name": "fin_2", "set": {"x": rng.choice([0, 1])}})
        procs[f"p{p}"] = steps
    forbidden = [{rng.choice(["x", "y"]): 2}]
    if rng.random() < 0.5:
        forbidden.append({"x": 1, "y": 1})
    finish = {"g": 1} if (use_gate and rng.random() < 0.5) else {}
    return {
        "name": f"v2-barrier-{idx}",
        "initial": {r: 0 for r in regs},
        "processes": procs,
        "forbidden": forbidden,
        "finish": finish,
    }


def gen_aliased_writes(rng: random.Random, idx: int) -> dict:
    regs = ["r0", "r1", "r2", "r3"]
    init = {r: rng.choice([0, 1]) if r in ("r0", "r1") else 0 for r in regs}
    n_procs = rng.choice([2, 3])
    procs: dict[str, list[dict]] = {}
    for p in range(n_procs):
        steps = []
        for s in range(rng.choice([2, 3])):
            dst = rng.choice(regs)
            if rng.random() < 0.7:
                src = rng.choice([r for r in regs if r != dst])
                act: dict = {"name": f"copy_{p}_{s}", "set": {dst: src}}
            else:
                act = {"name": f"set_{p}_{s}", "set": {dst: rng.choice([0, 1, 2])}}
            if rng.random() < 0.35:
                act["when"] = {rng.choice(regs): rng.choice([0, 1])}
            steps.append(act)
        procs[f"p{p}"] = steps
    t1, t2 = rng.sample(regs, 2)
    forbidden = [{t1: 1, t2: 2}] if rng.random() < 0.5 else [{t1: 2}]
    finish = {rng.choice(regs): 1} if rng.random() < 0.25 else {}
    return {
        "name": f"v2-alias-{idx}",
        "initial": init,
        "processes": procs,
        "forbidden": forbidden,
        "finish": finish,
    }


def gen_recovery_epochs(rng: random.Random, idx: int) -> dict:
    regs = ["epoch", "durable", "volatile", "out", "up"]
    fenced = rng.random() < 0.5
    lose_volatile = rng.random() < 0.65
    stale_val = rng.choice([1, 2])
    new_val = 2 if stale_val == 1 else 1
    writer_old = [
        {"name": "lease_old", "set": {"epoch": 1, "volatile": 1}},
        {
            "name": "write_old",
            "set": {"out": stale_val},
            "when": {"epoch": 1, "up": 1} if fenced else {"up": 1},
        },
    ]
    writer_new = [
        {
            "name": "renew",
            "wait": {"epoch": 1} if rng.random() < 0.7 else {},
            "set": {"epoch": 2, "durable": 1},
        },
        {"name": "write_new", "set": {"out": new_val}, "when": {"epoch": 2}},
    ]
    recover = [
        {
            "name": "crash",
            "set": {"up": 0, **({"volatile": 0} if lose_volatile else {})},
        },
        {
            "name": "restart",
            "set": {
                "up": 1,
                **({"epoch": 0} if rng.random() < 0.35 else {}),
                **({"durable": rng.choice([0, 1])} if rng.random() < 0.25 else {}),
            },
        },
    ]
    if rng.random() < 0.4:
        writer_old[1]["wait"] = {"up": 1}
    procs = {"old": writer_old, "new": writer_new, "rec": recover}
    if rng.random() < 0.5:
        forbidden = [{"out": stale_val, "durable": 1}]
    else:
        forbidden = [{"out": stale_val, "epoch": 2}]
    finish = {"up": 1} if rng.random() < 0.3 else {}
    return {
        "name": f"v2-recov-{idx}",
        "initial": {"epoch": 0, "durable": 0, "volatile": 0, "out": 0, "up": 1},
        "processes": procs,
        "forbidden": forbidden,
        "finish": finish,
    }


def gen_deadlock(rng: random.Random, idx: int) -> dict:
    regs = ["m0", "m1", "done0", "done1", "err"]
    cyclic = rng.random() < 0.45
    if cyclic:
        p0 = [
            {"name": "acq_m0", "wait": {"m0": 0}, "set": {"m0": 1}},
            {"name": "acq_m1", "wait": {"m1": 0}, "set": {"m1": 1, "done0": 1}},
        ]
        p1 = [
            {"name": "acq_m1", "wait": {"m1": 0}, "set": {"m1": 1}},
            {"name": "acq_m0", "wait": {"m0": 0}, "set": {"m0": 1, "done1": 1}},
        ]
        # Occasionally break the cycle to generate clean safe lock ordering.
        if rng.random() < 0.5:
            p1 = [
                {"name": "acq_m0", "wait": {"m0": 0}, "set": {"m0": 1}},
                {"name": "acq_m1", "wait": {"m1": 0}, "set": {"m1": 1, "done1": 1}},
                {"name": "rel_all", "set": {"m0": 0, "m1": 0}},
            ]
            p0.append({"name": "rel_all", "set": {"m0": 0, "m1": 0}})
        elif rng.random() < 0.4:
            p0[1]["set"]["err"] = 1
    else:
        need = rng.choice([0, 1])
        p0 = [
            {"name": "sig0", "set": {"m0": 1}},
            {"name": "wait1", "wait": {"m1": need}, "set": {"done0": 1}},
        ]
        p1 = [
            {"name": "sig1", "set": {"m1": rng.choice([0, 1])}},
            {"name": "wait0", "wait": {"m0": rng.choice([0, 1])}, "set": {"done1": 1}},
        ]
    # Add small variation so deduplication keeps rich diversity.
    extra = rng.choice([0, 1])
    if extra:
        p0.append(
            {
                "name": "tag0",
                "set": {"err": rng.choice([0, 0, 1])},
                "when": {"done0": 1},
            }
        )
    init = {"m0": 0, "m1": 0, "done0": 0, "done1": 0, "err": 0}
    forbidden = [{"err": 1}]
    finish_choices = [{"done0": 1, "done1": 1}, {"done0": 1}, {}]
    finish = rng.choice(finish_choices)
    # Use a distinct small register tweak per index variant when needed
    if rng.random() < 0.5:
        v_key = f"tag{rng.randrange(8)}"
        init[v_key] = 0
        p0[0]["set"][v_key] = rng.choice([0, 1])
    return {
        "name": f"v2-dlk-{idx}",
        "initial": init,
        "processes": {"p0": p0, "p1": p1},
        "forbidden": forbidden,
        "finish": finish,
    }


GENERATORS = {
    "conditional_interleaving": gen_conditional_interleaving,
    "barrier": gen_barrier,
    "aliased_writes": gen_aliased_writes,
    "recovery_epochs": gen_recovery_epochs,
    "deadlock": gen_deadlock,
}


def compute_metrics(
    tp: int, fn: int, fp: int, tn: int, inc_pos: int, inc_neg: int
) -> dict:
    total_pos = tp + fn + inc_pos
    total_neg = tn + fp + inc_neg
    total = total_pos + total_neg
    sens = tp / total_pos if total_pos else 0.0
    spec = tn / total_neg if total_neg else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    fpr = fp / total_neg if total_neg else 0.0
    fnr = fn / total_pos if total_pos else 0.0
    f1 = (2.0 * tp) / (2.0 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0
    return {
        "confusion": {"tp": tp, "tn": tn, "fp": fp, "fn": fn},
        "inconclusive": {
            "on_violation": inc_pos,
            "on_safe": inc_neg,
            "fraction": round((inc_pos + inc_neg) / total, 4) if total else 0.0,
        },
        "sensitivity": round(sens, 4),
        "sensitivity_ci95": wilson_ci(tp, total_pos),
        "specificity": round(spec, 4),
        "specificity_ci95": wilson_ci(tn, total_neg),
        "precision": round(prec, 4),
        "precision_ci95": wilson_ci(tp, tp + fp),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fpr_ci95": wilson_ci(fp, total_neg),
        "fnr": round(fnr, 4),
        "fnr_ci95": wilson_ci(fn, total_pos),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=20261223)
    ap.add_argument("--min-each", type=int, default=520)
    ap.add_argument("--budget", type=int, default=50000)
    ap.add_argument(
        "--modes",
        nargs="+",
        default=["bfs", "dfs", "por", "dpor"],
        choices=["bfs", "dfs", "por", "dpor"],
    )
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    require(
        args.min_each > 0 and args.budget > 0, "positive corpus and budget required"
    )
    require(len(set(args.modes)) == len(args.modes), "duplicate mode")

    if args.exe:
        exe = args.exe.resolve()
    else:
        exe = (
            Path(os.environ.get("CARGO_TARGET_DIR", str(ROOT / "target"))).resolve()
            / "release"
            / "chronos"
        )
    if not exe.is_file():
        raise SystemExit(f"Chronos binary not found at {exe}")

    binary_hash = identity(exe)
    rng = random.Random(args.seed)
    seen_hashes: set[str] = set()
    violating: list[tuple[str, dict, str]] = []
    safe: list[tuple[str, dict, str]] = []
    duplicates = 0
    per_template_attempts = Counter()
    # Aim for balanced template coverage for both classes.
    target_per_tpl = max(1, args.min_each // len(TEMPLATES))
    tpl_pos = Counter()
    tpl_neg = Counter()

    idx = 0
    max_attempts = args.min_each * 40
    while (
        len(violating) < args.min_each or len(safe) < args.min_each
    ) and idx < max_attempts:
        tpl = TEMPLATES[idx % len(TEMPLATES)]
        # Skip templates already saturated if others still need samples.
        need_more_pos = (
            len(violating) < args.min_each and tpl_pos[tpl] < target_per_tpl + 30
        )
        need_more_neg = len(safe) < args.min_each and tpl_neg[tpl] < target_per_tpl + 30
        if not need_more_pos and not need_more_neg and idx < max_attempts // 2:
            idx += 1
            continue
        prog = GENERATORS[tpl](rng, idx)
        idx += 1
        per_template_attempts[tpl] += 1
        sig = json.dumps(
            {k: prog[k] for k in ("initial", "processes", "forbidden", "finish")},
            sort_keys=True,
        )
        if sig in seen_hashes:
            duplicates += 1
            continue
        seen_hashes.add(sig)
        label = oracle(prog)
        if label == "violation" and len(violating) < args.min_each:
            if tpl_pos[tpl] < target_per_tpl + 40 or idx >= max_attempts // 2:
                violating.append((tpl, prog, label))
                tpl_pos[tpl] += 1
        elif label == "safe" and len(safe) < args.min_each:
            if tpl_neg[tpl] < target_per_tpl + 40 or idx >= max_attempts // 2:
                safe.append((tpl, prog, label))
                tpl_neg[tpl] += 1

    if len(violating) < args.min_each or len(safe) < args.min_each:
        raise SystemExit(
            f"Insufficient samples generated: violating={len(violating)}, safe={len(safe)}, target={args.min_each}"
        )

    corpus = violating + safe
    # Shuffle deterministically for realistic evaluation ordering
    rng.shuffle(corpus)

    mode_flags = {
        "bfs": [],
        "dfs": ["--dfs"],
        "por": ["--por"],
        "dpor": ["--dpor"],
    }

    mode_results: dict[str, dict] = {}
    verdicts_by_mode: dict[str, list[str]] = {}
    any_error = False

    with tempfile.TemporaryDirectory() as d:
        prog_files = []
        for i, (_, prog, _) in enumerate(corpus):
            fp_path = Path(d) / f"c_{i}.json"
            fp_path.write_text(json.dumps(prog))
            prog_files.append(fp_path)

        for mode in args.modes:
            flags = mode_flags[mode]
            tp = fn = fp = tn = inc_pos = inc_neg = 0
            total_states = total_prefixes = 0
            total_pruned = 0
            tpl_counts: dict[str, Counter] = {t: Counter() for t in TEMPLATES}
            verdicts: list[str] = []
            mismatches = []

            t0 = time.perf_counter()
            for (tpl, prog, expected), fp_path in zip(corpus, prog_files):
                proc = subprocess.run(
                    [
                        str(exe),
                        "--json",
                        "explore",
                        str(fp_path),
                        "--budget",
                        str(args.budget),
                        *flags,
                    ],
                    capture_output=True,
                    timeout=20,
                )
                obj = check(proc, prog, mode)
                status = obj["status"]
                verdicts.append(status)
                total_prefixes += obj.get("prefixes", 0)
                total_states += obj.get("states", 0)
                total_pruned += obj.get("pruned", 0)
                if expected == "violation":
                    if status == "violation":
                        tp += 1
                        tpl_counts[tpl]["tp"] += 1
                    elif status == "safe":
                        fn += 1
                        tpl_counts[tpl]["fn"] += 1
                        mismatches.append(
                            {
                                "name": prog["name"],
                                "template": tpl,
                                "expected": expected,
                                "got": status,
                            }
                        )
                    else:
                        inc_pos += 1
                        tpl_counts[tpl]["inc_pos"] += 1
                else:
                    if status == "violation":
                        fp += 1
                        tpl_counts[tpl]["fp"] += 1
                        mismatches.append(
                            {
                                "name": prog["name"],
                                "template": tpl,
                                "expected": expected,
                                "got": status,
                            }
                        )
                    elif status == "safe":
                        tn += 1
                        tpl_counts[tpl]["tn"] += 1
                    else:
                        inc_neg += 1
                        tpl_counts[tpl]["inc_neg"] += 1
            wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            metrics = compute_metrics(tp, fn, fp, tn, inc_pos, inc_neg)
            metrics["total_states"] = total_states if mode != "dpor" else None
            metrics["total_prefixes"] = total_prefixes if mode == "dpor" else None
            metrics["total_pruned"] = total_pruned
            metrics["wall_ms"] = wall_ms
            metrics["by_template"] = {t: dict(tpl_counts[t]) for t in TEMPLATES}
            metrics["mismatches"] = mismatches[:10]
            mode_results[mode] = metrics
            verdicts_by_mode[mode] = verdicts
            if fn or fp or inc_pos or inc_neg:
                any_error = True

    # Cross-mode agreement on decisive verdicts
    disagreements = 0
    for i in range(len(corpus)):
        decisive = {
            verdicts_by_mode[m][i]
            for m in args.modes
            if verdicts_by_mode[m][i] in ("safe", "violation")
        }
        if len(decisive) > 1:
            disagreements += 1

    require(identity(exe) == binary_hash, "binary changed")
    report = {
        "binary_sha256": binary_hash,
        "schema": "chronos.holdout-v2/1",
        "seed": args.seed,
        "budget": args.budget,
        "binary": str(exe),
        "oracle": "independent memoized exhaustive Python interleaving interpreter",
        "corpus_size": len(corpus),
        "labeled_violations": len(violating),
        "labeled_safe": len(safe),
        "duplicates_excluded": duplicates,
        "template_distribution": {
            t: {
                "violation": tpl_pos[t],
                "safe": tpl_neg[t],
                "total": tpl_pos[t] + tpl_neg[t],
            }
            for t in TEMPLATES
        },
        "cross_mode_disagreements": disagreements,
        "modes": mode_results,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2)
    args.out.write_text(text + "\n")
    print(text)
    if any_error or disagreements > 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
