"""Run after qualify.py. Compare one million resolved rows and two matched controls."""
import json, tempfile, subprocess, os
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.chdir(root)
exe=Path(os.environ.get("CARGO_TARGET_DIR","target")).resolve()/"release"/"chronos"
jobs=os.getenv('CHRONOS_JOBS','4')
def example(name, *args):
    return json.loads(subprocess.check_output(['cargo','run','--release','--locked','--example',name,'--',*args]))
def previous(name):
    return json.loads((root/'validation'/name).read_text())
if not __debug__: raise RuntimeError('Run without -O')
stress=example('pressure','--million')
old=previous('million-events.json')
assert all(stress[k]==old[k] for k in ('count','last','status'))
print('Verified streaming chain',stress,flush=True)
with tempfile.TemporaryDirectory() as d:
    out=Path(d)/'campaign'
    proc=subprocess.run([exe,'test','examples/campaign.json','--jobs',jobs,'--runs','1000000','--out',out])
    assert proc.returncode==4
    assert json.loads((out/'campaign.json').read_text())==previous('million/campaign.json')
    print('Verified all volatile batch digests',flush=True)
assert example('matched',jobs)==previous('matched.json')
print('Verified both durable control campaigns')
