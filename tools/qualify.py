"""Run all non-browser gates and produce comparable cross-host digest records."""
import json, os, subprocess, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.chdir(root)
def cmd(*a):
    subprocess.run(a,check=True)
cmd('cargo','fmt','--all','--','--check')
cmd('cargo','clippy','--workspace','--all-targets','--locked','--','-D','warnings')
cmd('cargo','test','--workspace','--release','--locked')
cmd('python3','tools/test_oracle.py')
cmd('python3','tools/grid.py')
cmd('cargo','build','--locked','--release','-p','chronos-cli')
bin=Path(os.getenv('CARGO_TARGET_DIR','target')).resolve()/'release'/'chronos'
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'proof'
    cmd(bin,'demo','--out',path)
    digests={}
    for manifest in sorted(path.glob('*/manifest.json')):
        data=json.loads(manifest.read_text())
        cmd(bin,'replay',manifest.parent,'--verify')
        digests[manifest.parent.name]=data['events']
    assert len(digests)==6
    for model,check in [('checkout','at_most_once'),('queue','unique_output')]:
        cmd(bin,'check',path/(model+'-bad')/'scenario.json','--expect',check)
    expected=json.loads((root/'validation'/'digests.json').read_text())
    if digests!=expected:
        raise SystemExit('Host failed frozen event digests '+str(digests))
    print('Six event digests matched the release reference.')
