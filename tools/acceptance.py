"""Acceptance tests for Chronos 0.3. Run after the CLI release build."""

import json, os, subprocess, tempfile, sys, itertools
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
exe = Path(os.getenv("CARGO_TARGET_DIR", "target")).resolve() / "release" / "chronos"


def call(code, *args):
    r = subprocess.run([exe, "--json", *args], capture_output=True, timeout=120)
    if r.returncode != code:
        raise RuntimeError((args, code, r.returncode, r.stdout[:500], r.stderr[:300]))
    return json.loads(r.stdout)


def linear(calls):
    for order in itertools.permutations(calls):
        state = 0
        for i, c in enumerate(order):
            if any(t["end"] < c["start"] for t in order[i + 1 :]):
                break
            if c["op"] == "write":
                state = c["value"]
            elif state != c["value"]:
                break
        else:
            return True
    return False


def suite():
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        starter = d / "chronos.json"
        call(0, "init", starter)
        call(5, "init", starter)
        call(0, "studio", starter, "--out", d / "studio.html")
        call(1, "run", starter, "--out", d / "original")
        call(0, "minimize", d / "original", "--out", d / "small")
        call(0, "replay", d / "small", "--verify")
        cp = d / "checkpoint.json"
        meta = call(0, "snapshot", starter, "--after", "1", "--out", cp)
        resumed = call(
            1, "resume", cp, "--model", meta["model"], "--digest", meta["digest"]
        )
        events = [
            json.loads(s)
            for s in (d / "original/events.jsonl").read_text().splitlines()
        ]
        assert resumed["events"] == events[1:]
        cp.write_bytes(cp.read_bytes() + b" ")
        call(3, "resume", cp, "--model", meta["model"], "--digest", meta["digest"])
        for name, code in [("once", 1), ("response", 4), ("ack", 4)]:
            rule = f"examples/{name}.json"
            call(code, "audit", d / "small", rule)
            call(0, "audit", "validation/demo/checkout-fixed", rule)
        h = d / "operations.json"
        for values in itertools.product((0, 1, 2), repeat=4):
            calls = [
                dict(op=op, start=start, end=end, value=v)
                for (op, start, end), v in zip(
                    [("write", 0, 3), ("read", 1, 2), ("write", 2, 4), ("read", 5, 6)],
                    values,
                )
            ]
            h.write_text(json.dumps(dict(initial=0, calls=calls)))
            ok = linear(calls)
            obj = call(int(not ok), "history", h)
            assert (obj["order"] is not None) == ok
        call(4, "history", "examples/history.json", "--budget", "1")
        call(
            4,
            "explore",
            "examples/protocols/increment-bad.json",
            "--dpor",
            "--budget",
            "1",
        )
        result = {}
        for file in sorted(Path("examples/consensus").glob("*.json")):
            code = int(file.stem.endswith("bad"))
            result[file.stem] = call(code, "explore", file)
            call(code, "explore", file, "--dfs", "--por")
        call(0, "replay", "validation/million/first", "--verify")
        print(
            json.dumps(
                {"history_checks": 81, "consensus": result}, indent=2, sort_keys=True
            )
        )


if __name__ == "__main__":
    suite()
