"""Independent schedule enumeration against the checkout teaching model."""
from collections import Counter
from oracle import ROOT, json, simulate
s=json.loads((ROOT/'examples/retry.json').read_text())
for policy in ('volatile','durable'):
    counts=Counter()
    for start in range(40):
        for duration in range(1,11):
            fault=dict(kind='outage',id='outage',start_ms=start,end_ms=start+duration)
            r=simulate(dict(s,policy=policy,faults=[fault]))
            expected='violation' if policy=='volatile' and 11<=start<=15 else 'pass'
            if r['status']!=expected:
                raise RuntimeError((policy,start,duration,r))
            counts[r['status']]+=1
    print(policy,dict(counts))
