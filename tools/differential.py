"""Small independent recursive interleaving oracle. No state merging or pruning."""
import json, os, random, subprocess, tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
exe = Path(os.environ.get("CARGO_TARGET_DIR", "target")).resolve() / "release/chronos"

def oracle(plan):
    programs = list(plan["processes"].values())
    def visit(regs, counters):
        def holds(test):
            return all(regs[k] == v for k, v in test.items())
        if any(holds(rule) for rule in plan["forbidden"]):
            return False
        enabled = False
        done = True
        for i, (pc, prog) in enumerate(zip(counters, programs)):
            if pc == len(prog):
                continue
            done = False
            a = prog[pc]
            if not holds(a.get("wait", {})):
                continue
            enabled = True
            state = regs.copy()
            if holds(a.get("when", {})):
                for name, value in a.get("set", {}).items():
                    state[name] = regs[value] if isinstance(value, str) else value
                for k, delta in a.get("add", {}).items():
                    state[k] += delta
            next_pc = counters.copy()
            next_pc[i] += 1
            if not visit(state, next_pc):
                return False
        return enabled or (done and holds(plan.get("finish", {})))
    return "safe" if visit(plan["initial"], [0]*len(programs)) else "violation"

def generated():
    rng = random.Random(7391)
    def key():
        return rng.choice("abc")
    def step():
        result = {"name": "transition"}
        if rng.randrange(2):
            result["set"] = {key(): rng.choice([0, 1, key()])}
        else:
            result["add"] = {key(): rng.choice([1, -1])}
        for kind, freq in (("wait", 8), ("when", 3)):
            if not rng.randrange(freq):
                result[kind] = {key(): rng.randrange(2)}
        return result
    for n in range(200):
        yield dict(name=f"sample-{n}",initial=dict(a=0,b=0,c=0),
                   processes={str(i):[step(),step()] for i in range(3)},
                   forbidden=[{key(): 1}],finish={key():0} if n%4==0 else {})

def main():
    counts = Counter()
    examples = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"program.json"
        fixtures = [json.loads(p.read_text()) for p in sorted(Path("examples/protocols").glob("*.json"))]
        for plan in fixtures+list(generated()):
            expected = oracle(plan)
            counts[expected] += 1
            path.write_text(json.dumps(plan))
            for opts in ([], ["--por"], ["--dfs"], ["--dfs","--por"]):
                run = subprocess.run([exe,"--json","explore",path,*opts], capture_output=True,timeout=10)
                obj = json.loads(run.stdout)
                if run.returncode != int(expected=="violation") or obj["status"] != expected:
                    raise AssertionError((plan, expected, opts, obj))
                counts["checks"] += 1
                counts["pruned_edges"] += obj["pruned"]
                if plan in fixtures and "--dfs" not in opts:
                    examples.setdefault(plan["name"], {})["reduced" if opts else "full"] = obj
    print(json.dumps(dict(totals=counts,fixtures=examples),indent=2,sort_keys=True))

if __name__ == "__main__":
    main()
