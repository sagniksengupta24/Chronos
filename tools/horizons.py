"""Differential horizon controls and independent deletion-minimality check."""

import json, os, subprocess, tempfile, time, sys
from pathlib import Path
from oracle import simulate, ROOT

sys.path.insert(0, str(ROOT / "bench"))
from contract import identity, require

exe = Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")).resolve() / "release/chronos"


def command(code, *args):
    p = subprocess.run([exe, "--json", *args], capture_output=True, timeout=30)
    require(p.returncode == code, (p.returncode, p.stderr))
    return json.loads(p.stdout)


def run():
    cases = []
    base = json.loads((ROOT / "examples/retry.json").read_text())
    for horizon in [180, 500, 1000, 5000, 10000]:
        for start in [1, 10, 11, 12, 13, 14, 15, 16, 30, horizon - 10]:
            for policy in ("volatile", "durable"):
                with tempfile.TemporaryDirectory() as tmp:
                    d = Path(tmp)
                    plan = dict(
                        base,
                        horizon_ms=horizon,
                        policy=policy,
                        faults=[
                            base["faults"][0],
                            dict(base["faults"][1], start_ms=start, end_ms=start + 8),
                        ],
                    )
                    file = d / "input.json"
                    file.write_text(json.dumps(plan))
                    expected = simulate(plan)["status"]
                    result = command(
                        {"violation": 1, "pass": 0, "inconclusive": 4}[expected],
                        "run",
                        file,
                        "--out",
                        d / "raw",
                    )
                    require(result["status"] == expected, plan)
                    row = dict(
                        horizon=horizon, start=start, policy=policy, status=expected
                    )
                    if expected == "violation":
                        t = time.monotonic()
                        r = command(0, "reduce", d / "raw", "--out", d / "min")
                        r.pop("path")
                        row.update(reduction=r, seconds=time.monotonic() - t)
                        reduced = json.loads((d / "min/scenario.json").read_text())
                        require(
                            r["minimal"]
                            and r["rule"] == result["reason"]
                            and simulate(reduced)["status"] == "violation",
                            "wrong failure",
                        )
                        require(
                            command(0, "replay", d / "min", "--verify")["verified"],
                            "replay",
                        )
                        faults = reduced["faults"]
                        for j in range(len(faults)):
                            require(
                                simulate(
                                    dict(reduced, faults=faults[:j] + faults[j + 1 :])
                                )["status"]
                                != "violation",
                                "nonminimal",
                            )
                    cases.append(row)
    require(any("reduction" in x for x in cases), "no reductions")
    print(json.dumps(dict(binary_sha256=identity(exe), cases=cases)))


if __name__ == "__main__":
    run()
