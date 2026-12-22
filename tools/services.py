"""Build and verify the optional loopback adapters. Install integrations/requirements.txt first."""

import json, os, subprocess, sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["CARGO_TARGET_DIR"] = str(
    Path(os.getenv("CARGO_TARGET_DIR", "target")).resolve()
)
subprocess.run(
    ["cargo", "build", "--release", "--locked", "-p", "chronos-cli"], check=True
)
manifest = ["--manifest-path", "integrations/axum/Cargo.toml"]
subprocess.run(["cargo", "fmt", *manifest, "--", "--check"], check=True)
subprocess.run(
    ["cargo", "clippy", *manifest, "--release", "--locked", "--", "-D", "warnings"],
    check=True,
)
subprocess.run(["cargo", "build", "--release", "--locked", *manifest], check=True)
result = json.loads(
    subprocess.check_output([sys.executable, "integrations/live.py"], timeout=120)
)
if result != json.loads(Path("validation/live.json").read_text()):
    raise RuntimeError(result)
print("Verified the live database and transport controls.")
