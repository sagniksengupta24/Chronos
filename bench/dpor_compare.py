"""Matched 0.6 and 0.7 DPOR engines on unchanged full consensus mutant inputs."""

import argparse, json, subprocess, tempfile, time, hashlib, statistics
from pathlib import Path
from collections import Counter
from mutations import variants, ROOT, exe
from holdout_v2 import oracle
from contract import check, require, identity


def run(old):
    digest = identity(exe)
    old_digest = hashlib.sha256(old.read_bytes()).hexdigest()
    counts = Counter()
    times = Counter()
    worst = Counter()
    n = 0
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "case.json"
        for path in sorted((ROOT / "examples/consensus").glob("*fixed.json")):
            for plan, edit in variants(json.loads(path.read_text())):
                f.write_text(json.dumps(plan))
                expected = oracle(plan)
                n += 1
                row = dict(
                    case=path.name,
                    edit=edit,
                    expected=expected,
                    program_sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
                )
                for tag, binary in (
                    [("old", old), ("new", exe)]
                    if n % 2
                    else [("new", exe), ("old", old)]
                ):
                    t = time.monotonic()
                    proc = subprocess.run(
                        [binary, "--json", "explore", f, "--budget", "50000", "--dpor"],
                        capture_output=True,
                        timeout=30,
                    )
                    elapsed = time.monotonic() - t
                    obj = check(proc, plan, "dpor")
                    require(
                        obj["status"] == expected
                        or tag == "old"
                        and obj["status"] == "inconclusive",
                        (tag, plan, obj),
                    )
                    row[tag] = dict(
                        status=obj["status"],
                        seconds=elapsed,
                        prefixes=obj["prefixes"],
                        contexts=obj.get("contexts"),
                        merged=obj.get("merged"),
                    )
                    counts[tag + "_" + obj["status"]] += 1
                    times[tag] += elapsed
                    worst[tag] = max(worst[tag], obj["prefixes"])
                print(json.dumps(row), flush=True)
    require(
        n == 1022
        and identity(exe) == digest
        and hashlib.sha256(old.read_bytes()).hexdigest() == old_digest,
        "identity or coverage",
    )
    print(
        json.dumps(
            dict(
                cases=n,
                counts=counts,
                seconds=times,
                max_prefixes=worst,
                baseline=old_digest,
                candidate=digest,
                budget=50000,
                old_budget_unit="prefixes",
                new_budget_unit="expanded_contexts",
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--baseline", type=Path, required=True)
    run(p.parse_args().baseline.resolve())
