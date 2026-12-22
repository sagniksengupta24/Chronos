"""Run the exact historic million-plan matched experiment and audit all formerly
unknown cases via independent Python event simulation plus bundle replays."""
import argparse, collections, hashlib, json, os, subprocess, sys
from pathlib import Path
from recovery_oracle import evaluate

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve() / "release/chronos"

def require(ok, why):
    if not ok:
        raise RuntimeError(why)

def read(path):
    return json.loads(path.read_text())

def audit(out, exe=BIN, replay=True):
    r = read(out / "recovery.json")
    frozen = read(ROOT / "validation/million/campaign.json")
    require(r["format"] == "chronos.recovery/1" and r["input"] == frozen["input"] and r["runs"] == 1000000 and r["seed"] == "42", "campaign identity")
    require(r["baseline"] == {"pass":499472,"violation":495306,"inconclusive":5222}, "historical verdicts")
    require(r["retry"]["inconclusive"] == r["durable"]["inconclusive"] == r["remaining_original_unknown"] == 0 and r["durable"] == {"pass":1000000,"violation":0,"inconclusive":0}, "recovery incomplete")
    require(len(r["shards"]) == 1000, "shard count")
    cases, transition, roots, witnesses, seen = 0, collections.Counter(), collections.Counter(), 0, set()
    aggregate=[collections.Counter() for _ in range(3)]
    files=set(out.glob("recovered-*.jsonl"))
    old={(x["shard"],x["case"]):x for x in map(json.loads,(ROOT/"validation/recovery-baseline-unknown.jsonl").read_text().splitlines())}
    require(len(old)==5222,"baseline unknown reference")
    for i, (s, f) in enumerate(zip(r["shards"], frozen["shards"])):
        require(s["index"] == i and s["baseline_digest"] == f["digest"] and s["baseline"] == {k:v for k,v in f.items() if k!="digest"}, "baseline drift")
        require(s["seed"] == str(42+i) and s["cases"]==1000, "shard identity")
        for j, counts in enumerate([{"pass":s["baseline"]["passed"],"violation":s["baseline"]["violations"],"inconclusive":s["baseline"]["inconclusive"]},s["retry"],s["durable"]]):
            require(sum(counts.values()) == 1000, "shard counts")
            aggregate[j].update(counts)
        transition.update(s["transitions"])
        n=f["inconclusive"]
        if not n: continue
        path=out/f"recovered-{i:04}.jsonl"; files.remove(path)
        rows=[json.loads(x) for x in path.read_text().splitlines()]
        require(len(rows)==n,"missing recovered schedules")
        for row in rows:
            key=(i,row["case"])
            require(row["shard"]==i and row["seed"]==s["seed"] and 0<=row["case"]<1000 and key not in seen,"duplicate case")
            seen.add(key)
            ref=old.pop(key)
            require(ref["faults"]==row["faults"] and ref["reason"]==row["baseline"]["reason"] and ref["last"]==row["baseline"]["last"],"original schedule mismatch")
            for label, model, policy in [("baseline","checkout/1","volatile"),("retry","checkout/2","volatile"),("durable","checkout/2","durable")]:
                cfg=dict(r["input"],model=model,policy=policy,faults=row["faults"])
                actual=evaluate(cfg)
                require(actual==row[label],(key,label,actual,row[label]))
            require(row["baseline"]["status"]=="inconclusive" and row["baseline"]["reason"]=="unconfirmed" and row["retry"]["status"]=="violation" and row["durable"]["status"]=="pass","recovery outcome")
            roots[(row["baseline"]["reason"],row["baseline"]["last"])]+=1
            cases+=1
        for label, model, policy in [("baseline","checkout/1","volatile"),("retry","checkout/2","volatile"),("durable","checkout/2","durable")]:
            witness=out/f"witness-{i:04}"/label
            cfg=read(witness/"scenario.json")
            require(cfg==dict(r["input"],model=model,policy=policy,faults=rows[0]["faults"]), "witness mismatch")
            require(read(witness/"manifest.json")["events"]==rows[0][label+"_trace"],"trace identity")
            if replay:
                subprocess.run([exe,"replay",witness,"--verify"],check=True,stdout=subprocess.DEVNULL)
            witnesses+=1
    require(not old and not files and cases==5222 and len(seen)==5222, "coverage")
    require(aggregate==[r["baseline"],r["retry"],r["durable"]] and transition==r["transitions"],"aggregates")
    summary=dict(binary_sha256=hashlib.sha256(Path(exe).read_bytes()).hexdigest(), cases=cases, oracle_checks=cases*3,
                 witness_bundles=witnesses, baseline=r["baseline"], retry=r["retry"], durable=r["durable"],
                 transitions=dict(transition), root_causes={f"{k[0]}@{k[1]}":v for k,v in roots.items()},
                 recovery_sha256=hashlib.sha256((out/"recovery.json").read_bytes()).hexdigest())
    return summary

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if not a.verify:
        proc=subprocess.run([BIN,"--json","recover",ROOT/"examples/campaign.json","--runs","1000000","--jobs",os.getenv("CHRONOS_JOBS","4"),"--out",a.out],capture_output=True,text=True)
        require(proc.returncode==1,proc.stderr+proc.stdout)
    print(json.dumps(audit(a.out),indent=2))
if __name__=="__main__": main()
