"""Single portable release runner for Chronos.

Modes:
  quick        - fmt, clippy, workspace tests, python oracle, grid, 6 digests
  full         - quick + debug tests, docs, extended, wasm, studio-ui, dashboard, vscode-routing, holdout
  stress       - million-event streaming chain + million-plan campaign + matched controls
  services     - live adapter matrix (strict by default; --allow-partial for diagnostics)
  cross-check  - TLC and Porcupine external comparator checks (requires --tlc and Go)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_step(name: str, cmd: list[str], cwd: Path = ROOT, env: dict | None = None) -> dict:
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    dt = round(time.monotonic() - t0, 3)
    return {
        "name": name,
        "cmd": cmd,
        "exit": proc.returncode,
        "seconds": dt,
        "status": "passed" if proc.returncode == 0 else "failed",
        "stderr_tail": proc.stderr[-800:] if proc.returncode != 0 else "",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "mode", choices=["quick", "full", "stress", "services", "cross-check"]
    )
    ap.add_argument("--tlc", type=Path, help="Path to pinned tla2tools.jar v1.7.4")
    ap.add_argument("--allow-partial", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    target = Path(os.environ.get("CARGO_TARGET_DIR", str(ROOT / "target"))).resolve()
    exe = target / "release" / "chronos"
    env = dict(os.environ, CARGO_TARGET_DIR=str(target))
    py = sys.executable

    steps: list[tuple[str, list[str], Path]] = []
    if args.mode in ("quick", "full"):
        steps.append(("qualify", [py, "tools/qualify.py"], ROOT))
    if args.mode == "full":
        steps.extend(
            [
                ("debug-tests", ["cargo", "test", "--workspace", "--locked"], ROOT),
                ("docs", ["cargo", "doc", "--workspace", "--no-deps", "--locked"], ROOT),
                ("extended", [py, "tools/extended.py"], ROOT),
                ("wasm", [py, "tools/studio.py"], ROOT),
                ("studio-ui", [py, "tools/browser_test.py"], ROOT),
                ("dashboard", [py, "bench/report.py"], ROOT),
                ("dashboard-ui", [py, "bench/report_test.py"], ROOT),
                ("vscode-routing", ["node", "vscode/test.js"], ROOT),
                ("holdout-dpor", [py, "bench/holdout_eval.py", "--mode", "dpor"], ROOT),
            ]
        )
    elif args.mode == "stress":
        steps.append(("stress", [py, "tools/stress.py"], ROOT))
    elif args.mode == "services":
        cmd = [py, "integrations/live.py"]
        if args.allow_partial:
            cmd.append("--allow-partial")
        steps.append(("services", cmd, ROOT))
    elif args.mode == "cross-check":
        if not args.tlc:
            raise SystemExit("--tlc /path/to/tla2tools.jar is required for cross-check")
        steps.append(("tlc", [py, "bench/tlc/run.py", str(args.tlc.resolve())], ROOT))
        steps.append(("porcupine", ["go", "run", ".", str(exe)], ROOT / "bench" / "porcupine"))

    results = []
    for name, cmd, cwd in steps:
        r = run_step(name, cmd, cwd=cwd, env=env)
        results.append(r)
        print(f"{name}: {r['status']} ({r['seconds']}s)", flush=True)
        if r["status"] != "passed":
            break

    failed = [r["name"] for r in results if r["status"] != "passed"]
    summary = {
        "mode": args.mode,
        "status": "failed" if failed else "passed",
        "failed": failed,
        "steps": results,
    }
    text = json.dumps(summary, indent=2)
    if args.out:
        args.out.write_text(text + "\n")
    else:
        print(text)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
