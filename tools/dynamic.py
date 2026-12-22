"""Compare dynamic backtracking against the independent exhaustive interpreter."""

from differential import ROOT, exe, oracle, generated
from pathlib import Path
from collections import Counter
import json, tempfile, subprocess, sys

counts = Counter()
cases = {}
with tempfile.TemporaryDirectory() as tmp:
    file = Path(tmp) / "case.json"
    fixtures = [
        json.loads(p.read_text())
        for p in sorted((ROOT / "examples/protocols").glob("*.json"))
    ]
    for state in fixtures + list(generated()):
        file.write_text(json.dumps(state))
        expected = oracle(state)
        result = subprocess.run(
            [exe, "explore", file, "--legacy-dpor" if "--historical" in sys.argv else "--dpor"], capture_output=True, timeout=10
        )
        obj = json.loads(result.stdout)
        if (
            result.returncode != int(expected == "violation")
            or expected != obj["status"]
        ):
            raise AssertionError((state, obj, expected))
        counts[expected] += 1
        counts["pruned"] += obj["pruned"]
        if state in fixtures:
            cases[state["name"]] = obj
print(json.dumps(dict(counts=counts, cases=cases), indent=2))
