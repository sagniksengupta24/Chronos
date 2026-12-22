"""Balanced bounded stress suite. Freeze corpus before running any engine."""

import argparse, collections, hashlib, json, os, random, subprocess, tempfile, time
from pathlib import Path
from contract import FLAGS, check, identity, require
from holdout_v2 import ROOT, GENERATORS, oracle, compute_metrics

FAMILIES = [
    "lease_expiry",
    "prefix_recovery",
    "snapshot",
    "producer_fencing",
    "partition_read",
    "mirror_ack",
    "clock_read",
    "handoff",
    "conditional_interleaving",
    "barrier",
    "aliased_writes",
    "recovery_epochs",
]


def canonical(plan):
    actors = sorted(
        json.dumps(
            [{k: v for k, v in a.items() if k != "name" and v != {}} for a in seq],
            sort_keys=True,
        )
        for seq in plan["processes"].values()
    )
    return hashlib.sha256(
        json.dumps(
            [plan["initial"], actors, plan["forbidden"], plan["finish"]], sort_keys=True
        ).encode()
    ).hexdigest()


def generate(rng, i, index):
    family = FAMILIES[i]
    if i < 8:
        tag = rng.choice(["fixed", "bad"])
        plan = json.loads(
            (ROOT / f"examples/incidents/incident-{i + 16}-{tag}.json").read_text()
        )
    else:
        plan = GENERATORS[family](rng, index)
    if i < 8 or family == "recovery_epochs":
        if family == "recovery_epochs" and rng.randrange(2):
            # Preserve durable epoch across restart and reject stale writes.
            p = plan["processes"]
            p["old"][0]["when"] = {"epoch": 0}
            p["old"][1]["when"] = {"epoch": 1, "up": 1}
            p["new"][0]["set"]["out"] = 0
            p["rec"][1]["set"] = {"up": 1}
        regs = sorted(plan["initial"])
        # A competing client changes one or two real model registers.
        # These stress variants do not represent the original incidents.
        actions = []
        for j in range(rng.randint(1, 2)):
            key = rng.choice(regs)
            act = {"name": f"interfere{j}", "set": {key: rng.choice([0, 1, 2] + regs)}}
            if rng.random() < 0.8:
                act["when"] = {rng.choice(regs): rng.randrange(2)}
            actions.append(act)
        plan["processes"]["competing"] = actions
    plan["name"] = f"v3-{family}-{index}"
    return plan


def freeze(seed, count):
    rng = random.Random(seed)
    seen = set()
    corpus = []
    for i, f in enumerate(FAMILIES):
        n = collections.Counter()
        for j in range(count * 300):
            plan = generate(rng, i, j)
            sig = canonical(plan)
            if sig in seen:
                continue
            seen.add(sig)
            expected = oracle(plan)
            if n[expected] < count:
                corpus.append(dict(template=f, plan=plan, expected=expected, id=sig))
                n[expected] += 1
            if sum(n.values()) == count * 2:
                break
        require(n["safe"] == n["violation"] == count, (f, n))
    rng.shuffle(corpus)
    return corpus


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=602371)
    p.add_argument("--count", type=int, default=210)
    p.add_argument("--dir", type=Path, required=True)
    a = p.parse_args()
    require(a.count > 0, "empty sample")
    a.dir.mkdir(parents=True, exist_ok=False)
    corpus = freeze(a.seed, a.count)
    manifest = a.dir / "corpus.json"
    manifest.write_text(json.dumps(corpus, sort_keys=True))
    binary = (
        Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")).resolve()
        / "release/chronos"
    )
    sha = identity(binary)
    result = dict(
        seed=a.seed,
        count=len(corpus),
        binary_sha256=sha,
        corpus_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        modes={},
    )
    errors = 0
    with tempfile.TemporaryDirectory() as td, (a.dir / "cases.jsonl").open("w") as out:
        file = Path(td) / "program.json"
        for mode, flags in FLAGS.items():
            totals = collections.Counter()
            groups = collections.defaultdict(collections.Counter)
            for item in corpus:
                plan = item["plan"]
                file.write_text(json.dumps(plan))
                t = time.monotonic()
                proc = subprocess.run(
                    [binary, "--json", "explore", file, "--budget", "50000", *flags],
                    capture_output=True,
                    timeout=15,
                )
                dt = time.monotonic() - t
                obj = check(proc, plan, mode)
                exp = item["expected"]
                got = obj["status"]
                errors += int(got != exp)
                bucket = {
                    "violation": {
                        "safe": "fn",
                        "violation": "tp",
                        "inconclusive": "inc_pos",
                    },
                    "safe": {
                        "safe": "tn",
                        "violation": "fp",
                        "inconclusive": "inc_neg",
                    },
                }[exp][got]
                totals[bucket] += 1
                groups[item["template"]][bucket] += 1
                print(
                    json.dumps(
                        dict(
                            id=item["id"],
                            template=item["template"],
                            expected=exp,
                            mode=mode,
                            seconds=dt,
                            result=obj,
                        )
                    ),
                    file=out,
                )
            metrics = compute_metrics(
                *(totals[k] for k in ("tp", "fn", "fp", "tn", "inc_pos", "inc_neg"))
            )
            metrics.update(
                by_family=groups,
                decisive_coverage=1
                - (totals["inc_pos"] + totals["inc_neg"]) / len(corpus),
                balanced_accuracy=(metrics["sensitivity"] + metrics["specificity"]) / 2,
            )
            result["modes"][mode] = metrics
    require(identity(binary) == sha, "binary changed")
    (a.dir / "summary.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
    require(errors == 0, errors)


if __name__ == "__main__":
    main()
