"""Known-seed, variable horizon/limits and compound fault regression."""
import collections, json, os, random, subprocess, tempfile
from pathlib import Path
from recovery_oracle import evaluate
from recovery_gate import require, BIN

ROOT=Path(__file__).resolve().parents[1]
def invoke(args, code):
    p=subprocess.run([BIN,'--json',*map(str,args)],capture_output=True,timeout=30)
    require(p.returncode==code,(args,p.returncode,p.stderr,p.stdout))
    return json.loads(p.stdout)

def cases():
    rng=random.Random(840581)
    base=json.loads((ROOT/'examples/campaign.json').read_text())
    for i in range(600):
        horizon=rng.choice([95,120,160,180,500,1000,5000,10000]); limit=rng.choice([1,3,8,16,64,128,256])
        if i%3==0:
            horizon=180; limit=64
        start=rng.randrange(0,min(horizon-1,150)); end=rng.randint(start+1,min(horizon,start+50))
        faults=[dict(kind='outage',id='restart',start_ms=start,end_ms=end)]
        for attempt in range(1,4):
            if rng.randrange(3)==0: faults.append(dict(kind='drop_ack',id=f'drop{attempt}',attempt=attempt))
            if rng.randrange(3)==0: faults.append(dict(kind='delay',id=f'delay{attempt}',attempt=attempt,kind_of_message=rng.choice(['ack','receive']),extra_ms=rng.randint(1,min(100,horizon))))
            if rng.randrange(3)==0: faults.append(dict(kind='duplicate',id=f'copy{attempt}',attempt=attempt,kind_of_message=rng.choice(['ack','receive']),after_ms=rng.randint(1,min(100,horizon))))
        if i%2==0:
            t=rng.randrange(horizon); u=rng.randint(t+1,horizon)
            a,b=rng.choice([('worker','client'),('client','worker')]);faults.append(dict(kind='partition',id='partition',**{'from':a,'to':b},start_ms=t,end_ms=u))
        if i%5==0: faults.append(dict(kind='drop_ack',id='firstloss',attempt=1)) if not any(f['kind']=='drop_ack' and f['attempt']==1 for f in faults) else None
        for model,policy in [('checkout/1','volatile'),('checkout/2','volatile'),('checkout/2','durable')]:
            yield i,dict(base,model=model,policy=policy,horizon_ms=horizon,max_events=limit,faults=faults)

def main():
    counts=collections.Counter(); reductions=0; rows=[]
    for i,plan in cases():
        expected=evaluate(plan)
        with tempfile.TemporaryDirectory() as d:
            tmp=Path(d); f=tmp/'plan.json'; f.write_text(json.dumps(plan)); out=tmp/'run'
            result=invoke(['run',f,'--out',out],{'pass':0,'violation':1,'inconclusive':4}[expected['status']])
            events=[json.loads(x) for x in (out/'events.jsonl').read_text().splitlines()]
            observed=dict(status=result['status'],reason=result['reason'],events=result['count'],last=result['ms'],state=events[-1]['state'])
            require(observed==expected, (plan,expected,result))
            counts[expected['status']+'_'+expected['reason']]+=1
            row=dict(id=i,plan=plan,expected=expected,observed=observed,digest=result['digest'])
            if expected['status']=='violation' and reductions<60:
                mini=tmp/'min'; r=invoke(['reduce',out,'--out',mini],0); q=json.loads((mini/'scenario.json').read_text())
                require(r['minimal'] and evaluate(q)['status']=='violation','reduction incorrect')
                for j in range(len(q['faults'])):
                    require(evaluate(dict(q,faults=q['faults'][:j]+q['faults'][j+1:]))['status']!='violation','nonminimal')
                require(invoke(['replay',mini,'--verify'],0)['verified'],'witness replay')
                row['reduced']=q; reductions+=1
            rows.append(row)
    require(len(rows)==1800 and reductions>=30 and any(k.startswith('inconclusive_') for k in counts) and any(k.startswith('violation_') for k in counts),'weak corpus')
    import hashlib
    print(json.dumps(dict(binary_sha256=hashlib.sha256(BIN.read_bytes()).hexdigest(),seed=840581,counts=counts,reductions=reductions,rows=rows)))
if __name__=='__main__': main()
