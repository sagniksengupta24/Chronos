"""Durable, replicated Chronos campaign coordinator. Standard library only.

Bind loopback only. For remote workers use a trusted SSH port-forward or other
authenticated encrypted tunnel; this is not an Internet-facing security boundary.
"""

import argparse
import hashlib
import hmac
import json
import os
import platform
import secrets
import sqlite3
import subprocess
import tempfile
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

RELEASE = "0.9.0-rc.1"
MAX_BODY = 2 * 1024 * 1024
ROOT = Path(__file__).resolve().parents[1]
HEX = set("0123456789abcdef")


class FleetError(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise FleetError(msg)


def unique(pairs):
    result = {}
    for k, v in pairs:
        need(k not in result, "duplicate JSON key")
        result[k] = v
    return result


def decode(raw):
    return json.loads(
        raw,
        object_pairs_hook=unique,
        parse_constant=lambda v: (_ for _ in ()).throw(FleetError("nonfinite value")),
    )


def canon(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def hashn(s, n=64):
    return isinstance(s, str) and len(s) == n and set(s) <= HEX


def private(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(canon(value))
        f.flush()
        os.fsync(f.fileno())


def validate_campaign(report, plan, seed):
    keys = ("passed", "violations", "inconclusive")
    need(
        set(report)
        == {"format", "input", "seed", "runs", "shard_size", *keys, "shards"},
        "report schema",
    )
    need(
        report["format"] == "chronos.campaign/1"
        and report["input"] == plan["scenario"]
        and report["seed"] == str(seed)
        and report["runs"] == plan["runs"]
        and report["shard_size"] == 1000,
        "campaign identity",
    )
    need(
        all(type(report[k]) is int and report[k] >= 0 for k in keys)
        and sum(report[k] for k in keys) == plan["runs"],
        "campaign totals",
    )
    expected = (plan["runs"] + 999) // 1000
    need(
        isinstance(report["shards"], list) and len(report["shards"]) == expected,
        "shards",
    )
    sums = dict.fromkeys(keys, 0)
    for i, s in enumerate(report["shards"]):
        n = min(1000, plan["runs"] - i * 1000)
        need(
            s["seed"] == str((seed + i) % (2**64))
            and s["cases"] == n
            and s["model"] == plan["scenario"]["model"]
            and s["policy"] == plan["scenario"]["policy"]
            and s["generator"] == "guided-v2"
            and s["unique_plans"] == n
            and hashn(s["digest"]),
            "shard identity",
        )
        need(
            all(type(s[k]) is int and s[k] >= 0 for k in keys)
            and sum(s[k] for k in keys) == n,
            "shard totals",
        )
        for k in keys:
            sums[k] += s[k]
    need(sums == {k: report[k] for k in keys}, "shard aggregation")
    return sha(canon(report))


SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE workers(id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, host TEXT, binary TEXT);
CREATE TABLE jobs(id INTEGER PRIMARY KEY, seed INTEGER NOT NULL, replica INTEGER NOT NULL,
 worker TEXT, lease TEXT, deadline REAL, attempts INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'queued', receipt TEXT, digest TEXT,
 UNIQUE(seed,replica), FOREIGN KEY(worker) REFERENCES workers(id));
CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, detail TEXT NOT NULL);
"""


class Store:
    def __init__(self, db):
        self.db = Path(db).resolve()
        need(self.db.is_file(), "missing database")
        with self.tx() as c:
            self.plan = decode(
                c.execute("SELECT value FROM meta WHERE key='plan'").fetchone()[0]
            )

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=FULL")
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def event(c, kind, row):
        c.execute(
            "INSERT INTO events(kind,detail) VALUES(?,?)", (kind, canon(row).decode())
        )

    def start(self):
        with self.tx() as c:
            rows = list(c.execute("SELECT id,worker FROM jobs WHERE status='leased'"))
            c.execute(
                "UPDATE jobs SET status='queued',worker=NULL,lease=NULL,deadline=NULL WHERE status='leased'"
            )
            self.event(
                c, "coordinator_started", {"invalidated": [dict(r) for r in rows]}
            )

    def expire(self, c):
        now = time.monotonic()
        rows = list(
            c.execute(
                "SELECT id,worker FROM jobs WHERE status='leased' AND deadline <= ?",
                (now,),
            )
        )
        for r in rows:
            self.event(c, "lease_expired", dict(r))
        c.execute(
            "UPDATE jobs SET status='queued',worker=NULL,lease=NULL,deadline=NULL WHERE status='leased' AND deadline <= ?",
            (now,),
        )

    def authenticate(self, worker, token):
        with self.tx() as c:
            row = c.execute(
                "SELECT token_hash FROM workers WHERE id=?", (worker,)
            ).fetchone()
            return row is not None and hmac.compare_digest(
                row["token_hash"], sha(token.encode())
            )

    def identify(self, c, worker, body):
        need(
            set(body) == {"host", "binary", "release", "scenario_digest"}
            and hashn(body["host"])
            and hashn(body["binary"]),
            "worker identity",
        )
        need(
            body["release"] == self.plan["release"]
            and body["scenario_digest"] == self.plan["scenario_digest"],
            "worker input mismatch",
        )
        record = c.execute(
            "SELECT host,binary FROM workers WHERE id=?", (worker,)
        ).fetchone()
        need(
            record["host"] is None
            or (record["host"], record["binary"]) == (body["host"], body["binary"]),
            "worker changed host or binary",
        )
        c.execute(
            "UPDATE workers SET host=?,binary=? WHERE id=?",
            (body["host"], body["binary"], worker),
        )

    def claim(self, worker, body):
        with self.tx() as c:
            self.identify(c, worker, body)
            self.expire(c)
            # One active task per worker, and no two replicas from the same
            # logical worker even through a restart.
            existing = c.execute(
                "SELECT * FROM jobs WHERE status='leased' AND worker=?", (worker,)
            ).fetchone()
            if existing:
                return self.lease_response(existing)
            job = c.execute(
                """SELECT j.* FROM jobs j WHERE j.status='queued'
              AND NOT EXISTS(SELECT 1 FROM jobs k WHERE k.seed=j.seed AND k.worker=?)
              ORDER BY j.id LIMIT 1""",
                (worker,),
            ).fetchone()
            if job is None:
                pending = c.execute(
                    "SELECT count(*) FROM jobs WHERE status!='done'"
                ).fetchone()[0]
                return {"status": "wait" if pending else "complete"}
            lease = secrets.token_hex(24)
            c.execute(
                "UPDATE jobs SET status='leased',worker=?,lease=?,deadline=?,attempts=attempts+1 WHERE id=?",
                (
                    worker,
                    lease,
                    time.monotonic() + self.plan["lease_seconds"],
                    job["id"],
                ),
            )
            row = c.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone()
            self.event(
                c,
                "claimed",
                {"id": row["id"], "worker": worker, "attempt": row["attempts"]},
            )
            return self.lease_response(row)

    def lease_response(self, row):
        return dict(
            status="leased",
            id=row["id"],
            seed=row["seed"],
            replica=row["replica"],
            lease=row["lease"],
            attempt=row["attempts"],
            runs=self.plan["runs"],
        )

    def submit(self, worker, body):
        need(
            set(body) == {"id", "lease", "report"}
            and type(body["id"]) is int
            and hashn(body["lease"], 48),
            "receipt schema",
        )
        with self.tx() as c:
            self.expire(c)
            job = c.execute("SELECT * FROM jobs WHERE id=?", (body["id"],)).fetchone()
            need(
                job is not None
                and job["worker"] == worker
                and job["lease"] == body["lease"],
                "stale or foreign lease",
            )
            digest = validate_campaign(body["report"], self.plan, job["seed"])
            if job["status"] == "done":
                need(digest == job["digest"], "conflicting duplicate")
                return {"status": "duplicate", "digest": digest}
            need(job["status"] == "leased", "lease not active")
            # A conflicting replica is durably retained and report() fails.
            c.execute(
                "UPDATE jobs SET status='done',deadline=NULL,receipt=?,digest=? WHERE id=?",
                (canon(body["report"]).decode(), digest, job["id"]),
            )
            self.event(
                c, "committed", {"id": job["id"], "worker": worker, "digest": digest}
            )
            return {"status": "accepted", "digest": digest}

    def report(self):
        with self.tx() as c:
            jobs = list(
                c.execute(
                    "SELECT id,seed,replica,worker,status,attempts,receipt,digest FROM jobs ORDER BY id"
                )
            )
            workers = [
                dict(x)
                for x in c.execute("SELECT id,host,binary FROM workers ORDER BY id")
            ]
            events = [
                dict(seq=x["seq"], kind=x["kind"], detail=decode(x["detail"]))
                for x in c.execute("SELECT * FROM events ORDER BY seq")
            ]
        receipts = []
        for j in jobs:
            d = dict(j)
            if d["receipt"] is not None:
                d["receipt"] = decode(d["receipt"])
            receipts.append(d)
        return audit(
            {"plan": self.plan, "workers": workers, "jobs": receipts, "events": events}
        )


def audit(data):
    plan = data["plan"]
    need(
        plan["format"] == "chronos.fleet/1"
        and plan["release"] == RELEASE
        and plan["scenario_digest"] == sha(canon(plan["scenario"])),
        "plan identity",
    )
    workers = {w["id"]: w for w in data["workers"]}
    need(
        set(workers) == set(plan["workers"]) and len(workers) == len(data["workers"]),
        "worker roster",
    )
    need(len(data["jobs"]) == len(plan["seeds"]) * 2, "task coverage")
    grouped = {}
    done = 0
    seen = set()
    ids = set()
    for row in data["jobs"]:
        need(type(row["id"]) is int and row["id"] not in ids, "duplicate task id")
        ids.add(row["id"])
        key = (row["seed"], row["replica"])
        need(
            key not in seen
            and row["seed"] in plan["seeds"]
            and row["replica"] in (0, 1),
            "task identity",
        )
        seen.add(key)
        if row["status"] == "done":
            need(
                row["worker"] in workers
                and row["attempts"] >= 1
                and hashn(workers[row["worker"]]["binary"])
                and hashn(workers[row["worker"]]["host"]),
                "worker provenance",
            )
            need(
                validate_campaign(row["receipt"], plan, row["seed"]) == row["digest"],
                "receipt digest",
            )
            done += 1
            grouped.setdefault(row["seed"], []).append(row)
        else:
            need(
                row["status"] in ("queued", "leased")
                and row["receipt"] is None
                and row["digest"] is None,
                "task state",
            )
    matched = 0
    divergent = []
    for seed, rows in grouped.items():
        if len(rows) == 2:
            if (
                rows[0]["worker"] != rows[1]["worker"]
                and rows[0]["digest"] == rows[1]["digest"]
            ):
                matched += 1
            else:
                divergent.append(seed)
    from collections import Counter

    events = data["events"]
    need(
        [e["seq"] for e in events] == list(range(1, len(events) + 1)),
        "event journal sequence",
    )
    claims = Counter(e["detail"]["id"] for e in events if e["kind"] == "claimed")
    commits = Counter(e["detail"]["id"] for e in events if e["kind"] == "committed")
    need(
        all(
            claims[r["id"]] == r["attempts"]
            and commits[r["id"]] == int(r["status"] == "done")
            for r in data["jobs"]
        ),
        "event journal accounting",
    )
    committed = {
        e["detail"]["id"]: e["detail"] for e in events if e["kind"] == "committed"
    }
    need(
        all(
            committed[r["id"]]
            == {"id": r["id"], "worker": r["worker"], "digest": r["digest"]}
            for r in data["jobs"]
            if r["status"] == "done"
        ),
        "commit journal details",
    )
    data["summary"] = {
        "tasks": len(data["jobs"]),
        "committed": done,
        "matched_seeds": matched,
        "divergent_seeds": divergent,
        "passed": matched == len(plan["seeds"]) and not divergent,
        "reported_host_ids": len({w["host"] for w in workers.values() if w["host"]}),
        "physical_hosts_verified": False,
    }
    return data


def init(folder, scenario, seeds, runs, workers, lease):
    need(
        2 <= workers <= 32
        and 1 <= seeds <= 128
        and 1 <= runs <= 10000
        and 0.2 <= lease <= 600,
        "configuration bounds",
    )
    folder.mkdir(mode=0o700, parents=False, exist_ok=False)
    cfg = decode(scenario.read_bytes())
    need(
        cfg.get("model") in ("checkout/1", "checkout/2", "queue/1")
        and cfg.get("horizon_ms", 0) >= 95
        and cfg.get("faults") == [],
        "campaign scenario",
    )
    ids = [f"worker-{i}" for i in range(workers)]
    plan = dict(
        format="chronos.fleet/1",
        run=secrets.token_hex(16),
        release=RELEASE,
        scenario=cfg,
        scenario_digest=sha(canon(cfg)),
        seeds=[42 + i * 1009 for i in range(seeds)],
        runs=runs,
        workers=ids,
        lease_seconds=lease,
    )
    db = folder / "fleet.sqlite"
    fd = os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    c = sqlite3.connect(db)
    try:
        c.executescript(SCHEMA)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=FULL")
        c.execute("INSERT INTO meta VALUES('plan',?)", (canon(plan).decode(),))
        for name in ids:
            token = secrets.token_hex(32)
            c.execute(
                "INSERT INTO workers(id,token_hash) VALUES(?,?)",
                (name, sha(token.encode())),
            )
            private(
                folder / (name + ".json"), {"id": name, "token": token, "plan": plan}
            )
        c.executemany(
            "INSERT INTO jobs(seed,replica) VALUES(?,?)",
            [(s, r) for s in plan["seeds"] for r in (0, 1)],
        )
        c.commit()
    finally:
        c.close()
    return db


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def reply(self, status, data):
        data = canon(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        try:
            self.connection.settimeout(5)
            worker = self.headers.get("X-Worker", "")
            token = self.headers.get("Authorization", "")
            if not token.startswith("Bearer ") or not self.server.store.authenticate(
                worker, token[7:]
            ):
                self.reply(401, {"error": "unauthorized"})
                return
            need(self.path in ("/claim", "/submit"), "unknown endpoint")
            need(not self.headers.get("Transfer-Encoding"), "unsupported encoding")
            n = int(self.headers.get("Content-Length", "-1"))
            need(0 <= n <= MAX_BODY, "body limit")
            body = decode(self.rfile.read(n))
            result = (
                self.server.store.claim
                if self.path == "/claim"
                else self.server.store.submit
            )(worker, body)
            self.reply(200, result)
        except (FleetError, ValueError, KeyError, TypeError) as e:
            self.reply(409, {"error": str(e)})
        except (OSError, sqlite3.Error):
            self.reply(503, {"error": "transport or store unavailable"})


def serve(db, port, ready=None):
    store = Store(db)
    # Exactly one coordinator for the database. OS lock releases on SIGKILL.
    import fcntl

    with open(str(db) + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        server.store = store
        store.start()
        if ready:
            private(ready, {"port": server.server_port})
        print(f"fleet listening 127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever(poll_interval=0.1)


def request(port, credentials, endpoint, body):
    req = Request(
        f"http://127.0.0.1:{port}/{endpoint}",
        data=canon(body),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + credentials["token"],
            "X-Worker": credentials["id"],
        },
    )
    with build_opener(ProxyHandler({})).open(req, timeout=10) as f:
        data = f.read(MAX_BODY + 1)
        need(len(data) <= MAX_BODY, "reply limit")
        return decode(data)


def worker_identity(credentials, exe, scenario):
    plan = credentials["plan"]
    need(decode(scenario.read_bytes()) == plan["scenario"], "local scenario differs")
    version = subprocess.check_output([exe, "--version"], text=True, timeout=10).strip()
    need(version == "chronos " + plan["release"], "local CLI version")
    return dict(
        release=plan["release"],
        scenario_digest=plan["scenario_digest"],
        host=sha((platform.node() + plan["run"]).encode()),
        binary=sha(exe.read_bytes()),
    )


def execute(exe, scenario, task, plan):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "run"
        p = subprocess.run(
            [
                exe,
                "--json",
                "test",
                scenario,
                "--runs",
                str(task["runs"]),
                "--jobs",
                "1",
                "--seed",
                str(task["seed"]),
                "--out",
                out,
            ],
            capture_output=True,
            timeout=120,
        )
        report = decode((out / "campaign.json").read_bytes())
        validate_campaign(report, plan, task["seed"])
        expected = 4 if report["inconclusive"] else 1 if report["violations"] else 0
        need(p.returncode == expected, "campaign exit mismatch")
        return report


def worker(config, port, exe, scenario, timeout):
    creds = decode(config.read_bytes())
    identity = worker_identity(creds, exe, scenario)
    deadline = time.monotonic() + timeout
    pending = None
    while time.monotonic() < deadline:
        try:
            if pending:
                try:
                    answer = request(port, creds, "submit", pending)
                    print(
                        canon(dict(id=pending["id"], status=answer["status"])).decode(),
                        flush=True,
                    )
                except HTTPError as e:
                    if e.code != 409:
                        raise
                    print("stale or rejected receipt; re-claiming", flush=True)
                pending = None
            task = request(port, creds, "claim", identity)
            if task["status"] == "complete":
                return
            if task["status"] == "wait":
                time.sleep(0.05)
                continue
            report = execute(exe, scenario, task, creds["plan"])
            need(sha(exe.read_bytes()) == identity["binary"], "CLI changed during work")
            pending = dict(id=task["id"], lease=task["lease"], report=report)
        except (URLError, TimeoutError, ConnectionError) as e:
            if isinstance(e, HTTPError) and e.code not in (503,):
                raise
            time.sleep(0.1)
    raise FleetError("worker deadline exceeded")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    a = sub.add_parser("init")
    a.add_argument("folder", type=Path)
    a.add_argument("--scenario", type=Path, default=ROOT / "examples/campaign.json")
    a.add_argument("--seeds", type=int, default=16)
    a.add_argument("--runs", type=int, default=1000)
    a.add_argument("--workers", type=int, default=3)
    a.add_argument("--lease", type=float, default=30)
    a = sub.add_parser("serve")
    a.add_argument("db", type=Path)
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--ready", type=Path)
    a = sub.add_parser("worker")
    a.add_argument("config", type=Path)
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--exe", type=Path, default=ROOT / "target/release/chronos")
    a.add_argument("--scenario", type=Path, default=ROOT / "examples/campaign.json")
    a.add_argument("--timeout", type=float, default=300)
    a = sub.add_parser("report")
    a.add_argument("db", type=Path)
    a.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.action == "init":
        print(init(a.folder, a.scenario, a.seeds, a.runs, a.workers, a.lease))
    elif a.action == "serve":
        serve(a.db, a.port, a.ready)
    elif a.action == "worker":
        worker(a.config, a.port, a.exe.resolve(), a.scenario.resolve(), a.timeout)
    else:
        data = Store(a.db).report()
        if a.out:
            private(a.out, data)
        print(json.dumps(data["summary"]))
        raise SystemExit(
            0
            if data["summary"]["passed"]
            else 4
            if not data["summary"]["divergent_seeds"]
            else 1
        )


if __name__ == "__main__":
    main()
