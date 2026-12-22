"""Matched replicated TCP campaigns with 2 and 4 workers."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fleet import Store, canon, init, need, sha
from fleet_gate import BIN, SCENARIO, SCRIPT, start


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    procs = []
    results = {}
    baseline = None
    try:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for workers in (2, 4):
                folder = root / f"fleet-{workers}"
                db = init(folder, SCENARIO, 32, 2000, workers, 30)
                server, port = start(
                    db,
                    root / f"ready-{workers}",
                    0,
                    a.out / f"server-{workers}.log",
                    procs,
                )
                start_time = time.monotonic()
                running = []
                for i in range(workers):
                    with (a.out / f"worker-{workers}-{i}.log").open("wb") as f:
                        w = subprocess.Popen(
                            [
                                sys.executable,
                                SCRIPT,
                                "worker",
                                folder / f"worker-{i}.json",
                                "--port",
                                str(port),
                                "--exe",
                                BIN,
                                "--scenario",
                                SCENARIO,
                                "--timeout",
                                "180",
                            ],
                            stdout=f,
                            stderr=f,
                        )
                    procs.append(w)
                    running.append(w)
                for w in running:
                    need(w.wait(185) == 0, "worker failed")
                elapsed = time.monotonic() - start_time
                report = Store(db).report()
                need(
                    report["summary"]["passed"] and report["summary"]["tasks"] == 64,
                    "replica mismatch",
                )
                receipts = {str(r["seed"]): r["digest"] for r in report["jobs"]}
                if baseline is None:
                    baseline = receipts
                else:
                    need(receipts == baseline, "worker-count nondeterminism")
                (a.out / f"fleet-{workers}.json").write_bytes(canon(report))
                results[str(workers)] = dict(
                    seconds=elapsed,
                    unique_plans_s=64000 / elapsed,
                    replicated_executions_s=128000 / elapsed,
                    receipt_digest=sha(canon(receipts)),
                    summary=report["summary"],
                )
                server.kill()
                server.wait(10)
        print(
            json.dumps(
                dict(
                    binary_sha256=sha(BIN.read_bytes()),
                    unique_per_run=64000,
                    replicated_per_run=128000,
                    workers=results,
                ),
                indent=2,
            )
        )
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)


if __name__ == "__main__":
    main()
