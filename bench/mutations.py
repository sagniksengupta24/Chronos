# Historical 338-case regression set. Run expanded_mutations.py for all consensus models.
"""No expected verdict is picked using the Rust output. Label all generated mutants."""

import copy, itertools, json, sys, tempfile, subprocess
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from differential import ROOT, exe, oracle


def variants(plan):
    seen = set()
    for actor, steps in plan["processes"].items():
        for pc, action in enumerate(steps):
            obj = copy.deepcopy(plan)
            obj["processes"][actor].pop(pc)
            yield obj, dict(actor=actor, pc=pc, operation="omit")
            if pc + 1 < len(steps) and action != steps[pc + 1]:
                obj = copy.deepcopy(plan)
                codes = obj["processes"][actor]
                codes[pc], codes[pc + 1] = codes[pc + 1], codes[pc]
                yield obj, dict(actor=actor, pc=pc, operation="swap_next")
            for field in ("set", "add", "wait", "when"):
                for k, old in action.get(field, {}).items():
                    for v in (None, 0, 1, 2):
                        if v == old:
                            continue
                        obj = copy.deepcopy(plan)
                        m = obj["processes"][actor][pc][field]
                        if v is None:
                            del m[k]
                        else:
                            m[k] = v
                        key = json.dumps(obj, sort_keys=True)
                        if key in seen:
                            continue
                        seen.add(key)
                        yield (
                            obj,
                            dict(
                                actor=actor, pc=pc, field=field, key=k, old=old, new=v
                            ),
                        )


def run():
    rows = []
    totals = Counter()
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / "mutant.json"
        for path in sorted((ROOT / "examples/protocols").glob("*fixed.json")) + sorted(
            p
            for p in (ROOT / "examples/consensus").glob("*fixed.json")
            if "paxos" not in p.name and not p.name.startswith("v2-")
        ):
            base = json.loads(path.read_text())
            for obj, edit in variants(base):
                expect = oracle(obj)
                file.write_text(json.dumps(obj))
                proc = subprocess.run(
                    [exe, "explore", file, "--dpor"], capture_output=True, timeout=10
                )
                r = json.loads(proc.stdout)
                if r["status"] != expect or proc.returncode != int(
                    expect == "violation"
                ):
                    raise AssertionError((path, edit, expect, r))
                totals[expect] += 1
                rows.append(
                    dict(
                        base=base["name"],
                        edit=edit,
                        oracle=expect,
                        observed=r["status"],
                        reason=r["reason"],
                    )
                )
    return dict(totals=totals, items=rows)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
