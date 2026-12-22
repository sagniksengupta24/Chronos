"""Run an independently specified two-client counter on TLC 1.7.4 and Chronos."""

import hashlib, json, os, sys, shutil, tempfile, subprocess, re
from pathlib import Path

root = Path(__file__).resolve().parents[2]
os.chdir(root)
jar = Path(sys.argv[1]).resolve()
if (
    hashlib.sha256(jar.read_bytes()).hexdigest()
    != "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
):
    raise RuntimeError("Expected the pinned v1.7.4 tla2tools.jar")
exe = Path(os.getenv("CARGO_TARGET_DIR", "target")).resolve() / "release" / "chronos"
rows = []
for atomic in (False, True):
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(root / "bench/tlc/Counter.tla", d)
        Path(d, "Counter.cfg").write_text(
            f"CONSTANT Atomic = {str(atomic).upper()}\nINIT Init\nNEXT Next\nINVARIANT Correct\n"
        )
        result = subprocess.run(
            [
                "java",
                "-XX:+UseParallelGC",
                "-Xmx384m",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                "1",
                "-seed",
                "42",
                "Counter",
            ],
            cwd=d,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=60,
        )
        ok = "Model checking completed. No error has been found." in result.stdout
        broken = "Invariant Correct is violated" in result.stdout
        if (ok, broken, result.returncode == 0) != (atomic, not atomic, atomic):
            raise RuntimeError(result.stdout)
        case = "fixed" if atomic else "bad"
        native = subprocess.run(
            [exe, "explore", f"examples/protocols/increment-{case}.json"],
            capture_output=True,
        )
        obj = json.loads(native.stdout)
        if obj["status"] != ("safe" if ok else "violation"):
            raise RuntimeError(obj)
        states = int(re.search(r"(\d+) distinct states found", result.stdout).group(1))
        rows.append(
            dict(
                case=case,
                tlc_distinct=states,
                tlc_violation=broken,
                chronos_states=obj["states"],
                chronos_verdict=obj["status"],
            )
        )
print(json.dumps(rows, indent=2))
