"""Exercise real TCP worker processes, lease expiration, crash/restart,
duplicate delivery, malformed receipts, divergent replica and exact local replay.
Credentials and database remain temporary; evidence contains no worker secrets.
"""

import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError

from fleet import (
    ROOT,
    FleetError,
    Store,
    audit,
    canon,
    decode,
    execute,
    init,
    need,
    request,
    sha,
    worker_identity,
)

BIN = (
    Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve()
    / "release/chronos"
)
SCRIPT = ROOT / "tools/fleet.py"
SCENARIO = ROOT / "examples/campaign.json"


def wait_file(p, proc):
    for _ in range(200):
        if p.exists():
            return decode(p.read_bytes())
        need(proc.poll() is None, "process exited before ready")
        time.sleep(0.025)
    raise RuntimeError("ready timeout")


def rejection(fn, code=409):
    try:
        fn()
    except HTTPError as e:
        need(e.code == code, (e.code, code))
        return
    raise RuntimeError("unexpected acceptance")


def start(db, ready, port, logs, procs):
    with logs.open("ab") as f:
        proc = subprocess.Popen(
            [
                sys.executable,
                SCRIPT,
                "serve",
                db,
                "--port",
                str(port),
                "--ready",
                ready,
            ],
            stdout=f,
            stderr=f,
        )
    procs.append(proc)
    return proc, wait_file(ready, proc)["port"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    procs = []
    started = time.monotonic()
    checks = {}
    try:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            folder = d / "lab"
            db = init(folder, SCENARIO, 12, 1000, 4, 3.0)
            creds = [
                decode((folder / f"worker-{i}.json").read_bytes()) for i in range(4)
            ]
            identities = [worker_identity(c, BIN, SCENARIO) for c in creds]
            server, port = start(db, d / "ready1", 0, a.out / "coordinator.log", procs)
            reject = lambda c, e, b, code=409: rejection(
                lambda: request(port, c, e, b), code
            )
            reject(dict(creds[0], token="bad"), "claim", identities[0], 401)
            checks["wrong_token"] = True
            reject(creds[0], "claim", dict(identities[0], scenario_digest="0" * 64))
            checks["wrong_scenario"] = True
            # A separate process obtains a lease then dies before executing.
            marker = d / "claimed"
            code = """import sys,time,json
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from fleet import request,decode,private
c=decode(Path(sys.argv[2]).read_bytes())
t=request(int(sys.argv[3]),c,'claim',json.loads(sys.argv[4]))
private(Path(sys.argv[5]),t)
time.sleep(300)
"""
            victim = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    code,
                    str(ROOT / "tools"),
                    str(folder / "worker-0.json"),
                    str(port),
                    json.dumps(identities[0]),
                    str(marker),
                ]
            )
            procs.append(victim)
            old = wait_file(marker, victim)
            need(old["status"] == "leased", "victim lease")
            victim.kill()
            victim.wait(10)
            checks["worker_sigkill"] = victim.returncode < 0
            old_report = execute(BIN, SCENARIO, old, creds[0]["plan"])
            time.sleep(3.1)
            task = request(port, creds[1], "claim", identities[1])
            need(
                task["id"] == old["id"] and task["attempt"] == old["attempt"] + 1,
                "lease not reassigned",
            )
            reject(
                creds[0],
                "submit",
                dict(id=old["id"], lease=old["lease"], report=old_report),
            )
            checks["expired_lease_rejected"] = True
            # Crash the coordinator with live lease. SQLite persists state; reboot
            # invalidates old token and reassigns the same job.
            server.kill()
            server.wait(10)
            checks["coordinator_sigkill"] = server.returncode < 0
            # Start a real worker while the coordinator is unavailable; it must
            # reconnect after restart instead of reporting success or losing work.
            wlogs = []
            with (a.out / "worker-3.log").open("wb") as f:
                w = subprocess.Popen(
                    [
                        sys.executable,
                        SCRIPT,
                        "worker",
                        folder / "worker-3.json",
                        "--port",
                        str(port),
                        "--exe",
                        BIN,
                        "--scenario",
                        SCENARIO,
                        "--timeout",
                        "120",
                    ],
                    stdout=f,
                    stderr=f,
                )
            procs.append(w)
            wlogs.append(w)
            time.sleep(0.3)
            need(w.poll() is None, "worker did not retry transport")
            server, port = start(
                db, d / "ready2", port, a.out / "coordinator.log", procs
            )
            reject(
                creds[1],
                "submit",
                dict(id=task["id"], lease=task["lease"], report=old_report),
            )
            checks["restart_lease_rejected"] = True
            checks["transport_reconnect"] = True
            # One manual HTTP round trip, with malformed, foreign, duplicate, and
            # conflicting retry controls, then remaining workers execute normally.
            task = request(port, creds[0], "claim", identities[0])
            need(task["status"] == "leased", "manual lease")
            report = execute(BIN, SCENARIO, task, creds[0]["plan"])
            body = dict(id=task["id"], lease=task["lease"], report=report)
            bad = copy.deepcopy(body)
            bad["report"]["passed"] += 1
            reject(creds[0], "submit", bad)
            checks["bad_accounting_rejected"] = True
            reject(creds[2], "submit", body)
            checks["foreign_lease_rejected"] = True
            need(
                request(port, creds[0], "submit", body)["status"] == "accepted",
                "commit",
            )
            need(
                request(port, creds[0], "submit", body)["status"] == "duplicate",
                "idempotency",
            )
            checks["idempotent_duplicate"] = True
            bad = copy.deepcopy(body)
            bad["report"]["shards"][0]["digest"] = "f" * 64
            reject(creds[0], "submit", bad)
            checks["conflicting_duplicate_rejected"] = True
            # Once a receipt is committed, kill the coordinator before a
            # client retries the acknowledgment; the durable duplicate path must work.
            server.kill()
            server.wait(10)
            server, port = start(
                db, d / "ready4", port, a.out / "coordinator.log", procs
            )
            need(
                request(port, creds[0], "submit", body)["status"] == "duplicate",
                "committed receipt lost across restart",
            )
            checks["duplicate_after_restart"] = True
            for i in range(3):
                with (a.out / f"worker-{i}.log").open("wb") as f:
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
                            "120",
                        ],
                        stdout=f,
                        stderr=f,
                    )
                procs.append(w)
                wlogs.append(w)
            for w in wlogs:
                need(w.wait(125) == 0, "worker failed")
            data = Store(db).report()
            need(
                data["summary"]
                == dict(
                    tasks=24,
                    committed=24,
                    matched_seeds=12,
                    divergent_seeds=[],
                    passed=True,
                    reported_host_ids=1,
                    physical_hosts_verified=False,
                ),
                "replica results",
            )
            # Independently execute every seed on the verifier, compare both replicas.
            for seed in data["plan"]["seeds"]:
                ref = execute(
                    BIN,
                    SCENARIO,
                    dict(seed=seed, runs=data["plan"]["runs"]),
                    data["plan"],
                )
                need(
                    all(j["receipt"] == ref for j in data["jobs"] if j["seed"] == seed),
                    "direct comparison",
                )
            checks["direct_oracle_replay"] = True
            events = [e["kind"] for e in data["events"]]
            need(
                events.count("coordinator_started") == 3
                and events.count("lease_expired") >= 1
                and events.count("committed") == 24,
                "fault journal",
            )
            checks["persisted_restart"] = True
            (a.out / "fleet.json").write_bytes(canon(data))
            server.kill()
            server.wait(10)
            # Deliberately divergent but structurally valid receipt: never pass.
            f2 = d / "conflict"
            db2 = init(f2, SCENARIO, 1, 100, 2, 10)
            server2, port2 = start(
                db2, d / "ready3", 0, a.out / "divergence.log", procs
            )
            for i in range(2):
                c = decode((f2 / f"worker-{i}.json").read_bytes())
                task = request(port2, c, "claim", worker_identity(c, BIN, SCENARIO))
                r = execute(BIN, SCENARIO, task, c["plan"])
                if i:
                    r["shards"][0]["digest"] = "f" * 64
                request(
                    port2,
                    c,
                    "submit",
                    dict(id=task["id"], lease=task["lease"], report=r),
                )
            div = Store(db2).report()
            need(
                div["summary"]["divergent_seeds"] == [42]
                and not div["summary"]["passed"],
                "divergence not detected",
            )
            (a.out / "divergent.json").write_bytes(canon(div))
            checks["divergent_replica_detected"] = True
            server2.kill()
            server2.wait(10)
            # Tampering with exported evidence must fail raw audit.
            corrupt = copy.deepcopy(data)
            corrupt["jobs"][0]["receipt"]["passed"] += 1
            try:
                audit(corrupt)
            except FleetError:
                checks["tampered_evidence_rejected"] = True
            need(checks.get("tampered_evidence_rejected"), "tamper accepted")
            summary = dict(
                binary_sha256=sha(BIN.read_bytes()),
                checks=checks,
                results=data["summary"],
                direct_campaigns=12,
                model_executions=36000,
                elapsed_s=time.monotonic() - started,
                fleet_sha256=sha((a.out / "fleet.json").read_bytes()),
                divergence_sha256=sha((a.out / "divergent.json").read_bytes()),
            )
            (a.out / "summary.json").write_bytes(canon(summary))
            print(json.dumps(summary, indent=2))
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)


if __name__ == "__main__":
    main()
