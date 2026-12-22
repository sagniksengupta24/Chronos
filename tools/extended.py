"""Run after qualify.py. Includes loopback sockets and a controlled child process restart."""

from pathlib import Path
import json, os, subprocess, sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
exe = Path(os.getenv("CARGO_TARGET_DIR", "target")).resolve() / "release" / "chronos"


def compare(file, *args):
    data = json.loads(subprocess.check_output(args))
    if data != json.loads((root / "validation" / file).read_text()):
        raise SystemExit(f"Different result for {file}\n{data}")
    print(f"Matched {file}", flush=True)


subprocess.run([exe, "regress", "validation/branch.json"], check=True)
for d in sorted(Path("validation/demo").glob("*/manifest.json")):
    subprocess.run([exe, "replay", d.parent, "--verify"], check=True)
compare("differential.json", sys.executable, "tools/differential.py")
compare("paired.json", "cargo", "run", "--release", "--locked", "--example", "paired")
manifest = ["--manifest-path", "research/Cargo.toml"]
subprocess.run(["cargo", "fmt", *manifest, "--", "--check"], check=True)
subprocess.run(
    [
        "cargo",
        "clippy",
        *manifest,
        "--release",
        "--locked",
        "--all-targets",
        "--",
        "-D",
        "warnings",
    ],
    check=True,
)
compare(
    "comparison.json",
    "cargo",
    "run",
    *manifest,
    "--release",
    "--locked",
    "--bin",
    "compare",
)
subprocess.run(["cargo", "test", *manifest, "--release", "--locked"], check=True)
compare("dynamic.json", sys.executable, "tools/dynamic.py", "--historical")
subprocess.run([sys.executable, "tools/dynamic.py"], check=True)
compare("mutations.json", sys.executable, "bench/mutations.py")
# Frozen acceptance.json predates the eight expanded protocol cases.
# Run all cases. Check legacy records exactly and enforce the expanded set separately.
actual = json.loads(subprocess.check_output([sys.executable, "tools/acceptance.py"]))
legacy = json.loads((root / "validation/acceptance.json").read_text())
extra = set(actual["consensus"]) - set(legacy["consensus"])
required = {
    f"v2-{name}-{tag}"
    for name in [
        "raft-election-log",
        "paxos-multi-ballot",
        "two-phase-abort-recovery",
        "lease-fencing-skew",
    ]
    for tag in ("bad", "fixed")
}
if extra != required:
    raise SystemExit(f"Unexpected consensus set {extra ^ required}")
for name in sorted(extra):
    row = actual["consensus"].pop(name)
    if row["program"] != name or row["status"] != (
        "violation" if name.endswith("-bad") else "safe"
    ):
        raise SystemExit(f"Expanded protocol mismatch {row}")
if actual != legacy:
    raise SystemExit("Frozen acceptance mismatch")
print("Matched acceptance.json plus eight expanded protocol cases")
