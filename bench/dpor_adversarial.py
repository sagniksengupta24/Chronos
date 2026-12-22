"""Independent randomized guarded-command cases plus register/actor renaming.
The seed and corpus digest are fixed before invoking any candidate.
"""

import argparse, copy, hashlib, json, os, random, subprocess, tempfile, time
from collections import Counter
from pathlib import Path
from holdout_v2 import oracle, ROOT, compute_metrics
from contract import check, identity, require


def gen(rng, n):
    keys = [f"r{i}" for i in range(rng.randint(2, 5))]
    initial = {k: rng.randrange(2) for k in keys}
    processes = {}

    def guard():
        return {
            k: rng.randint(-1, 2)
            for k in rng.sample(keys, rng.randint(1, min(2, len(keys))))
        }

    for i in range(rng.randint(2, 5)):
        actions = []
        for j in range(rng.randint(1, 3)):
            st = {"name": f"step{j}"}
            writes = rng.sample(keys, rng.randint(0, len(keys)))
            split = rng.randrange(len(writes) + 1)
            st["set"] = {k: rng.choice(keys + [-1, 0, 1, 2]) for k in writes[:split]}
            st["add"] = {k: rng.choice([-1, 0, 1]) for k in writes[split:]}
            if rng.random() < 0.15:
                st["wait"] = guard()
            if rng.random() < 0.55:
                st["when"] = guard()
            actions.append(st)
        processes[f"p{i}"] = actions
    return dict(
        name=f"adv-{n}",
        initial=initial,
        processes=processes,
        forbidden=[guard() for _ in range(rng.randint(1, 3))],
        finish=guard() if rng.random() < 0.3 else {},
    )


def rename(p):
    q = copy.deepcopy(p)
    keys = {k: f"renamed_{i}" for i, k in enumerate(reversed(sorted(p["initial"])))}

    def new(m, expr=False):
        return {
            keys[k]: (keys[v] if expr and isinstance(v, str) else v)
            for k, v in m.items()
        }

    q["initial"] = new(q["initial"])
    q["forbidden"] = [new(x) for x in q["forbidden"]]
    q["finish"] = new(q["finish"])
    q["processes"] = {
        f"actor_{i}": [
            {
                "name": f"action{j}",
                **{
                    f: new(a.get(f, {}), f == "set")
                    for f in ("wait", "when", "set", "add")
                },
            }
            for j, a in enumerate(p["processes"][k])
        ]
        for i, k in enumerate(reversed(sorted(p["processes"])))
    }
    q["name"] += "-renamed"
    return q


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seed", type=int, required=True)
    a.add_argument("--each", type=int, default=1000)
    a.add_argument("--dir", type=Path, required=True)
    a = a.parse_args()
    require(a.each > 0, "positive case count")
    a.dir.mkdir(parents=True, exist_ok=False)
    rng = random.Random(a.seed)
    counts = Counter()
    seen = set()
    corpus = []
    for i in range(a.each * 80):
        p = gen(rng, i)
        sig = hashlib.sha256(
            json.dumps(
                {k: v for k, v in p.items() if k != "name"}, sort_keys=True
            ).encode()
        ).hexdigest()
        if sig in seen:
            continue
        seen.add(sig)
        expected = oracle(p)
        if counts[expected] >= a.each:
            continue
        counts[expected] += 1
        corpus.append(dict(id=sig, plan=p, expected=expected))
        if len(corpus) == 2 * a.each:
            break
    require(len(corpus) == 2 * a.each, counts)
    raw = json.dumps(corpus, sort_keys=True).encode()
    (a.dir / "corpus.json").write_bytes(raw)
    bin = (
        Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")).resolve()
        / "release/chronos"
    )
    digest = identity(bin)
    tested = Counter()
    times = Counter()
    with tempfile.TemporaryDirectory() as d, (a.dir / "cases.jsonl").open("w") as out:
        f = Path(d) / "case.json"
        for item in corpus:
            for p, mode in [
                (item["plan"], "original"),
                (rename(item["plan"]), "renamed"),
            ]:
                expected = item["expected"]
                require(oracle(p) == expected, "renaming changed oracle")
                f.write_text(json.dumps(p))
                start = time.monotonic()
                proc = subprocess.run(
                    [bin, "--json", "explore", f, "--dpor"],
                    capture_output=True,
                    timeout=30,
                )
                elapsed = time.monotonic() - start
                result = check(proc, p, "dpor")
                require(result["status"] == expected, (p, expected, result))
                bfs = None
                if mode == "original":
                    bfs = check(
                        subprocess.run(
                            [bin, "--json", "explore", f, "--budget", "50000"],
                            capture_output=True,
                            timeout=30,
                        ),
                        p,
                        "bfs",
                    )
                    require(bfs["status"] == expected, (p, bfs))
                tested[mode] += 1
                times[mode] += elapsed
                print(
                    json.dumps(
                        dict(
                            id=item["id"],
                            mode=mode,
                            expected=expected,
                            result=result,
                            seconds=elapsed,
                            bfs=bfs,
                        )
                    ),
                    file=out,
                )
    require(identity(bin) == digest, "binary changed")
    summary = dict(
        seed=a.seed,
        binary_sha256=digest,
        corpus_sha256=hashlib.sha256(raw).hexdigest(),
        cases=dict(counts),
        tested=tested,
        bfs_checks=len(corpus),
        seconds=times,
    )
    (a.dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
