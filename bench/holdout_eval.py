"""Independent sealed evaluation harness for Chronos explore/history verdicts.

Generates a deterministic, fixed-seed corpus of >= 100 violating cases and >= 100
valid controls labeled strictly by the independent exhaustive Python oracle
(never by Chronos output). Reports sensitivity, false positives, precision,
inconclusive rate, and 95% Wilson score confidence intervals.
"""

from __future__ import annotations

import argparse
from contract import identity, require, check
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from differential import oracle  # independent Python exhaustive interpreter


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> list[float]:
    if total == 0:
        return [0.0, 1.0]
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def make_program(rng: random.Random, idx: int) -> dict:
    regs = ["a", "b", "c", "d"]

    def make_step(step_idx: int) -> dict:
        st: dict = {"name": f"s{step_idx}"}
        if rng.randrange(2):
            k = rng.choice(regs)
            v = rng.choice([0, 1, rng.choice(regs)])
            st["set"] = {k: v}
        else:
            k = rng.choice(regs)
            st["add"] = {k: rng.choice([-1, 1])}
        if rng.randrange(7) == 0:
            st["wait"] = {rng.choice(regs): rng.randrange(2)}
        if rng.randrange(3) == 0:
            st["when"] = {rng.choice(regs): rng.randrange(2)}
        return st

    n_procs = rng.choice([2, 3])
    procs = {
        f"p{i}": [make_step(j) for j in range(rng.choice([1, 2]))]
        for i in range(n_procs)
    }
    target = rng.choice(regs)
    forbidden = [{target: 1}]
    finish = {rng.choice(regs): 0} if idx % 3 == 0 else {}
    return {
        "name": f"sealed-{idx}",
        "initial": {r: 0 for r in regs},
        "processes": procs,
        "forbidden": forbidden,
        "finish": finish,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=20261222)
    ap.add_argument("--min-each", type=int, default=120)
    ap.add_argument("--mode", choices=["bfs", "por", "dpor"], default="dpor")
    ap.add_argument("--budget", type=int, default=50000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    require(
        args.min_each > 0 and args.budget > 0, "positive corpus and budget required"
    )

    exe = (
        Path(os.environ.get("CARGO_TARGET_DIR", str(ROOT / "target"))).resolve()
        / "release"
        / "chronos"
    )
    if not exe.is_file():
        raise SystemExit(f"Chronos binary not found at {exe}")

    binary_hash = identity(exe)
    rng = random.Random(args.seed)
    seen_hashes = set()
    violating = []
    safe = []
    duplicates = 0
    idx = 0
    while len(violating) < args.min_each or len(safe) < args.min_each:
        prog = make_program(rng, idx)
        idx += 1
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
            violating.append((prog, label))
        elif label == "safe" and len(safe) < args.min_each:
            safe.append((prog, label))

    corpus = violating + safe
    tp = fn = fp = tn = inc_pos = inc_neg = 0
    flags = {"bfs": [], "por": ["--por"], "dpor": ["--dpor"]}[args.mode]

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "case.json"
        for prog, expected in corpus:
            p.write_text(json.dumps(prog))
            proc = subprocess.run(
                [
                    str(exe),
                    "--json",
                    "explore",
                    str(p),
                    "--budget",
                    str(args.budget),
                    *flags,
                ],
                capture_output=True,
                timeout=15,
            )
            obj = check(proc, prog, args.mode)
            status = obj["status"]
            if expected == "violation":
                if status == "violation":
                    tp += 1
                elif status == "safe":
                    fn += 1
                else:
                    inc_pos += 1
            else:
                if status == "violation":
                    fp += 1
                elif status == "safe":
                    tn += 1
                else:
                    inc_neg += 1

    total_pos = len(violating)
    total_neg = len(safe)
    total = total_pos + total_neg
    sens = tp / total_pos if total_pos else 0.0
    fpr = fp / total_neg if total_neg else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    require(identity(exe) == binary_hash, "binary changed")
    report = {
        "binary_sha256": binary_hash,
        "seed": args.seed,
        "mode": args.mode,
        "budget": args.budget,
        "corpus_size": total,
        "labeled_violations": total_pos,
        "labeled_safe": total_neg,
        "duplicates_excluded": duplicates,
        "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "inconclusive": {
            "on_violation": inc_pos,
            "on_safe": inc_neg,
            "fraction": round((inc_pos + inc_neg) / total, 4),
        },
        "sensitivity": round(sens, 4),
        "sensitivity_ci95": wilson_ci(tp, total_pos),
        "false_positive_rate": round(fpr, 4),
        "false_positive_ci95": wilson_ci(fp, total_neg),
        "precision": round(prec, 4),
        "precision_ci95": wilson_ci(tp, tp + fp),
    }
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)
    if fn or fp or inc_pos or inc_neg:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
