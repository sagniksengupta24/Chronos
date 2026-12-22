"""Rebuild the single-file offline interactive lab with a Rust/WASM engine."""
from pathlib import Path
import base64, tempfile, subprocess, os
root=Path(__file__).resolve().parents[1]
os.chdir(root)
target=Path(os.environ.get('CARGO_TARGET_DIR','target')).resolve()
wasm='wasm32-unknown-unknown'
for flags in (['-p','chronos-cli'],['-p','chronos-web','--target',wasm]):
    env=os.environ.copy()
    if wasm in flags:
        cargo_home=Path(os.environ.get('CARGO_HOME',Path.home()/'.cargo')).resolve()
        remaps=[f'--remap-path-prefix={root}=/chronos',f'--remap-path-prefix={cargo_home}=/cargo']
        existing=env.get('CARGO_ENCODED_RUSTFLAGS','')
        env['CARGO_ENCODED_RUSTFLAGS']='\x1f'.join(([existing] if existing else [])+remaps)
    subprocess.run(['cargo','build','--release','--locked',*flags],check=True,env=env)
with tempfile.TemporaryDirectory() as d:
    report=Path(d)/'demo'
    exe=target/'release'/('chronos.exe' if os.name=='nt' else 'chronos')
    subprocess.run([exe,'demo','--out',report],check=True)
    data=base64.b64encode((target/wasm/'release/chronos_web.wasm').read_bytes()).decode()
    html=(report/'Studio.html').read_text()
    assert html.count('__CHRONOS_WASM__')==1
    Path('Chronos-Studio.html').write_text(html.replace('__CHRONOS_WASM__',data))
print('Built',root/'Chronos-Studio.html')
