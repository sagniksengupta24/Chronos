"""Generate the offline ChronosBench view exclusively from release records."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
def read(name):
    return json.loads((root/"validation"/(name+".json")).read_text())

batch=read("million/campaign")
fixed=read("matched")
assert len(batch["shards"])==len(fixed["shards"])==1000
series=[]
for a,b in zip(batch["shards"],fixed["shards"]):
    assert int(a["seed"])==b["seed"]
    series.append([b["seed"],a["passed"],a["violations"],a["inconclusive"],b["durable"]["pass"],b["durable"].get("inconclusive",0),b["durable_v2"]["pass"],a["digest"]])
data=dict(series=series,cases=read('acceptance')['consensus'],controls=read('live')['results'],counter=read('tlc'),histories=read('porcupine'),mutants=read('mutations')['totals'])
html=(root/'bench/report.template').read_text().replace('/*RECORDS*/null',json.dumps(data,separators=(',',':')).replace('<','\\u003c'))
(root/'ChronosBench.html').write_text(html)
