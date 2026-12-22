"""Reproducible local qualification. External gates are reported separately."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from collections import Counter

from contract import FLAGS, identity, replay, require, unique
from dpor_adversarial import rename
from fleet import audit as audit_fleet
from fleet import canon as fleet_canon
from fleet import sha as fleet_sha
from holdout_v2 import oracle
from mutations import variants
from recovery_fuzz import cases as recovery_cases
from recovery_gate import audit as audit_recovery
from recovery_oracle import evaluate as recovery_oracle
from sealed_eval import verify as verify_sealed


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def tree():
    paths = [
        p
        for p in ROOT.rglob("*")
        if p.is_file()
        and not set(p.relative_to(ROOT).parts)
        & {
            ".git",
            ".venv",
            "__pycache__",
            "target",
            "runs",
            "node_modules",
            ".ruff_cache",
        }
    ]
    return hashlib.sha256(
        json.dumps(sorted((str(p.relative_to(ROOT)), sha(p)) for p in paths)).encode()
    ).hexdigest()


def steps(exe, out):
    py = sys.executable
    return {
        "contract": [py, "bench/test_contract.py"],
        "optimized": [py, "-O", "bench/test_contract.py"],
        "oracle": [py, "tools/test_oracle.py"],
        "grid": [py, "tools/grid.py"],
        "v1": [py, "bench/holdout_eval.py", "--mode", "dpor"],
        "v2": [
            py,
            "bench/holdout_v2.py",
            "--exe",
            str(exe),
            "--out",
            str(out / "holdout.json"),
        ],
        "v3": [py, "bench/holdout_v3.py", "--dir", str(out / "v3")],
        "adversarial": [
            py,
            "bench/dpor_adversarial.py",
            "--seed",
            "76054931",
            "--dir",
            str(out / "adversarial"),
        ],
        "recovery": [py, "tools/recovery_gate.py", "--out", str(out / "recovery")],
        "recovery-fuzz": [py, "tools/recovery_fuzz.py"],
        "fleet": [py, "tools/fleet_gate.py", "--out", str(out / "fleet")],
        "fleet-bench": [py, "tools/fleet_bench.py", "--out", str(out / "fleet-bench")],
        "sealed": [py, "tools/sealed_eval.py", "gate", str(out / "sealed")],
        "horizons": [py, "tools/horizons.py"],
        "protocols": [py, "tools/acceptance.py"],
        "mutations": [py, "bench/expanded_mutations.py"],
        "services": [py, "tools/services.py"],
        "incidents": [
            py,
            "bench/incident_runner.py",
            "--bin",
            str(exe),
            "--out",
            str(out / "incidents.json"),
        ],
        "apps": [py, "integrations/reference_apps.py", "--out", str(out / "apps.json")],
        "node": ["node", "integrations/sdk_node.js"],
        "editor-routing": ["node", "vscode/test.js"],
        "studio": [py, "tools/browser_test.py"],
        "dashboard": [py, "bench/report_test.py"],
        "performance": [py, "tools/bench_runtime.py"],
    }


def files(out):
    return {
        str(p.relative_to(out)): sha(p)
        for p in out.rglob("*")
        if p.is_file() and p != out / "manifest.json"
    }


def read(p):
    return json.loads(p.read_text(), object_pairs_hook=unique)


def validate_counts(m, n):
    require(
        m["confusion"] == dict(tp=n, tn=n, fp=0, fn=0)
        and m["inconclusive"] == dict(on_violation=0, on_safe=0, fraction=0),
        "incomplete or wrong classifications",
    )


def verify(out, exe):
    m = read(out / "manifest.json")
    digest = identity(exe)
    require(
        m["release"] == "0.9.0-rc.1" and m["binary"] == digest and m["tree"] == tree(),
        "build mismatch",
    )
    require(m["artifacts"] == files(out), "artifact digest mismatch")
    expected = steps(exe, out)
    require(
        set(m["steps"]) == set(expected) and m["pass"] is True,
        "missing or failed gates",
    )
    for name, cmd in expected.items():
        row = m["steps"][name]
        require(
            row["exit"] == 0
            and row["binary"] == digest
            and row["command"] == cmd
            and row["id"] == m["id"]
            and m["start"] <= row["start"] <= row["end"] <= m["end"],
            name,
        )
        for stream in ("stdout", "stderr"):
            require((out / (name + "." + stream)).is_file(), name)
    for name, n in [("v1", 120), ("v2", 520), ("v3", 2520)]:
        r = read(out / (name + ".stdout"))
        require(r["binary_sha256"] == digest, name)
        if name == "v1":
            validate_counts(r, n)
        else:
            require(set(r["modes"]) == set(FLAGS), name)
            for v in r["modes"].values():
                validate_counts(v, n)
    r = read(out / "v3.stdout")
    require(sha(out / "v3/corpus.json") == r["corpus_sha256"], "corpus mismatch")
    cases = {x["id"]: x for x in read(out / "v3/corpus.json")}
    corpus = {key: x["expected"] for key, x in cases.items()}
    for x in cases.values():
        require(oracle(x["plan"]) == x["expected"], "V3 oracle mismatch")
    require(len(corpus) == 5040, "duplicate cases")
    remaining = {(key, mode) for key in corpus for mode in FLAGS}
    for line in (out / "v3/cases.jsonl").read_text().splitlines():
        x = json.loads(line, object_pairs_hook=unique)
        remaining.remove((x["id"], x["mode"]))
        require(
            x["expected"] == x["result"]["status"] == corpus[x["id"]],
            "raw verdict mismatch",
        )
        require(
            x["result"]["program"] == cases[x["id"]]["plan"]["name"], "case identity"
        )
        if x["result"]["status"] == "violation":
            replay(cases[x["id"]]["plan"], x["result"])
    require(not remaining, "missing cases")
    # Recompute oracle labels and independently replay each violating witness.
    a = read(out / "adversarial.stdout")
    require(
        a["binary_sha256"] == digest
        and a["tested"] == {"original": 2000, "renamed": 2000},
        "adversarial summary",
    )
    require(
        sha(out / "adversarial/corpus.json") == a["corpus_sha256"], "adversarial corpus"
    )
    ac = {x["id"]: x for x in read(out / "adversarial/corpus.json")}
    require(len(ac) == 2000, "adversarial duplicate")
    for x in ac.values():
        require(oracle(x["plan"]) == x["expected"], "oracle label")
    left = {(i, k) for i in ac for k in ("original", "renamed")}
    for line in (out / "adversarial/cases.jsonl").read_text().splitlines():
        x = json.loads(line, object_pairs_hook=unique)
        left.remove((x["id"], x["mode"]))
        p = ac[x["id"]]
        plan = rename(p["plan"]) if x["mode"] == "renamed" else p["plan"]
        r = x["result"]
        require(
            r["status"] == x["expected"] == p["expected"]
            and r["program"] == plan["name"],
            "adversarial verdict",
        )
        if r["status"] == "violation":
            replay(plan, r)
        if x["mode"] == "original":
            b = x["bfs"]
            require(
                b["strategy"] == "bfs"
                and b["status"] == x["expected"]
                and b["program"] == plan["name"],
                "BFS mismatch",
            )
            if b["status"] == "violation":
                replay(plan, b)
    require(not left, "missing adversarial cases")
    rows = [
        json.loads(line, object_pairs_hook=unique)
        for line in (out / "mutations.stdout").read_text().splitlines()
    ]
    summary = rows.pop()
    require(
        len(rows) == 1022 and summary["binary_sha256"] == digest, "mutation coverage"
    )
    require(
        len({json.dumps([r["case"], r["edit"]], sort_keys=True) for r in rows})
        == len(rows),
        "duplicate mutations",
    )
    require(
        all(x["por"] == x["dpor"] == x["expected"] for x in rows), "mutation verdict"
    )
    require(
        Counter(k + "_" + x[k] for k in ("por", "dpor") for x in rows)
        == summary["counts"],
        "mutation counts",
    )
    by_edit = {json.dumps([r["case"], r["edit"]], sort_keys=True): r for r in rows}
    for model in sorted((ROOT / "examples/consensus").glob("*fixed.json")):
        for plan, edit in variants(read(model)):
            row = by_edit.pop(json.dumps([model.name, edit], sort_keys=True))
            verdict = oracle(plan)
            require(row["expected"] == verdict, "mutation oracle")
            for mode in ("por", "dpor"):
                r = row[mode + "_result"]
                require(
                    r["program"] == plan["name"] and r["status"] == verdict,
                    "mutation raw",
                )
                if verdict == "violation":
                    replay(plan, r)
    require(not by_edit, "unexpected mutant")
    recovery = read(out / "recovery.stdout")
    require(
        recovery == audit_recovery(out / "recovery", exe, replay=False),
        "recovery audit",
    )
    fuzz = read(out / "recovery-fuzz.stdout")
    require(fuzz["binary_sha256"] == digest and fuzz["seed"] == 840581, "fuzz identity")
    expected_cases = list(recovery_cases())
    require(len(fuzz["rows"]) == len(expected_cases) == 1800, "fuzz coverage")
    count = Counter()
    reduced_count = 0
    for row, (i, plan) in zip(fuzz["rows"], expected_cases):
        actual = recovery_oracle(plan)
        require(
            row["id"] == i
            and row["plan"] == plan
            and row["expected"] == row["observed"] == actual,
            "fuzz oracle",
        )
        count[actual["status"] + "_" + actual["reason"]] += 1
        if "reduced" in row:
            q = row["reduced"]
            require(
                actual["status"] == recovery_oracle(q)["status"] == "violation",
                "shrink",
            )
            require(
                all(
                    recovery_oracle(
                        dict(q, faults=q["faults"][:j] + q["faults"][j + 1 :])
                    )["status"]
                    != "violation"
                    for j in range(len(q["faults"]))
                ),
                "shrink minimality",
            )
            reduced_count += 1
    require(
        count == fuzz["counts"] and reduced_count == fuzz["reductions"] == 60,
        "fuzz totals",
    )
    fleet = read(out / "fleet.stdout")
    f = read(out / "fleet/fleet.json")
    d = read(out / "fleet/divergent.json")
    require(
        fleet["binary_sha256"] == digest
        and fleet["fleet_sha256"] == sha(out / "fleet/fleet.json")
        and fleet["divergence_sha256"] == sha(out / "fleet/divergent.json"),
        "fleet identity",
    )
    require(
        fleet["results"] == f["summary"] == audit_fleet(f)["summary"]
        and f["summary"]["passed"]
        and f["summary"]["matched_seeds"] == 12,
        "fleet results",
    )
    require(
        d["summary"] == audit_fleet(d)["summary"]
        and d["summary"]["divergent_seeds"] == [42]
        and not d["summary"]["passed"],
        "divergenthal",
    )
    require(
        len(fleet["checks"]) == 16
        and all(x is True for x in fleet["checks"].values())
        and fleet["direct_campaigns"] == 12,
        "fleet fault controls",
    )
    bench = read(out / "fleet-bench.stdout")
    require(
        bench["binary_sha256"] == digest
        and bench["replicated_per_run"] == 128000
        and bench["unique_per_run"] == 64000,
        "fleet benchmark identity",
    )
    receipts = []
    for w in ("2", "4"):
        report = read(out / f"fleet-bench/fleet-{w}.json")
        require(
            report["summary"]
            == audit_fleet(report)["summary"]
            == bench["workers"][w]["summary"]
            and report["summary"]["matched_seeds"] == 32
            and report["summary"]["passed"],
            "fleet benchmark",
        )
        receipt = {str(r["seed"]): r["digest"] for r in report["jobs"]}
        require(
            fleet_sha(fleet_canon(receipt)) == bench["workers"][w]["receipt_digest"],
            "fleet receipt digest",
        )
        receipts.append(receipt)
    require(receipts[0] == receipts[1], "fleet worker count invariance")
    require(
        read(out / "sealed.stdout") == verify_sealed(out / "sealed", digest, tree()),
        "challenge evidence",
    )
    inc = read(out / "incidents.json")
    require(
        inc["binary_sha256"] == digest
        and inc["strict"]
        and sorted(x["id"] for x in inc["incidents"] if x["status"] == "pass")
        == [f"INC-{i:02}" for i in range(1, 26)]
        and len(inc["incidents"]) == 25,
        "incident coverage",
    )
    require(
        read(out / "performance.stdout")["measurements"]["candidate"]["binary_sha256"]
        == digest,
        "performance identity",
    )
    print("Verified local qualification", m["id"], digest)


def run(out, exe):
    out.mkdir(parents=True, exist_ok=False)
    digest = identity(exe)
    require(
        subprocess.check_output([exe, "--version"], text=True).strip()
        == "chronos 0.9.0-rc.1",
        "version",
    )
    env = dict(
        os.environ,
        CHRONOS_EXPECT_SHA256=digest,
        CARGO_TARGET_DIR=str(exe.parent.parent),
    )
    m = dict(
        release="0.9.0-rc.1",
        id=uuid.uuid4().hex,
        start=time.time(),
        binary=digest,
        tree=tree(),
        lock=sha(ROOT / "Cargo.lock"),
        platform=platform.platform(),
        python=sys.version,
        rust=subprocess.check_output(["rustc", "-Vv"], text=True),
        steps={},
    )
    for k, cmd in steps(exe, out).items():
        print(k, flush=True)
        row = dict(binary=identity(exe), command=cmd, start=time.time(), id=m["id"])
        with (
            (out / (k + ".stdout")).open("wb") as stdout,
            (out / (k + ".stderr")).open("wb") as stderr,
        ):
            try:
                row["exit"] = subprocess.run(
                    cmd, cwd=ROOT, env=env, stdout=stdout, stderr=stderr, timeout=3600
                ).returncode
            except (OSError, subprocess.TimeoutExpired) as e:
                stderr.write(str(e).encode())
                row["exit"] = -1
        row["end"] = time.time()
        require(identity(exe) == digest, "changed executable")
        m["steps"][k] = row
    m["end"] = time.time()
    m["pass"] = all(x["exit"] == 0 for x in m["steps"].values())
    m["artifacts"] = files(out)
    (out / "manifest.json").write_text(json.dumps(m, indent=2))
    verify(out, exe)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["run", "verify"])
    p.add_argument("out", type=Path)
    args = p.parse_args()
    exe = (
        Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve()
        / "release/chronos"
    )
    (run if args.mode == "run" else verify)(args.out.resolve(), exe)
