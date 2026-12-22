"""All consensus mutations, including Paxos and v2. Require decisive oracle agreement."""

import json, subprocess, tempfile
from pathlib import Path
from collections import Counter
from mutations import variants, exe, ROOT
from holdout_v2 import oracle
from contract import check, identity, require, FLAGS


def run():
    counts = Counter()
    digest = identity(exe)
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "case.json"
        for path in sorted((ROOT / "examples/consensus").glob("*fixed.json")):
            for plan, edit in variants(json.loads(path.read_text())):
                f.write_text(json.dumps(plan))
                expected = oracle(plan)
                row = dict(case=path.name, edit=edit, expected=expected)
                for mode, budget in [("por", 100000), ("dpor", 50000)]:
                    proc = subprocess.run(
                        [
                            exe,
                            "--json",
                            "explore",
                            f,
                            *FLAGS[mode],
                            "--budget",
                            str(budget),
                        ],
                        capture_output=True,
                        timeout=30,
                    )
                    result = check(proc, plan, mode)
                    row[mode] = result["status"]
                    row[mode + "_result"] = result
                    row[mode + "_work"] = {
                        key: result.get(key)
                        for key in (
                            "states",
                            "prefixes",
                            "contexts",
                            "merged",
                            "pruned",
                        )
                        if key in result
                    }
                    require(
                        row[mode] == expected,
                        row,
                    )
                    counts[mode + "_" + row[mode]] += 1
                print(json.dumps(row), flush=True)
    require(sum(counts.values()) > 0 and digest == identity(exe), "incomplete")
    print(json.dumps(dict(counts=counts, binary_sha256=digest)))


if __name__ == "__main__":
    run()
