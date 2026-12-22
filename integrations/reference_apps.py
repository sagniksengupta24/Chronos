"""10 local reference application workloads for Chronos.

IMPORTANT: Every workload in this module is a local REFERENCE APPLICATION
implemented with disposable temporary SQLite databases and/or ephemeral
loopback HTTP servers (127.0.0.1:0). They are NOT independent external
open-source applications.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import http.server
import json
import sqlite3
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, List, Optional

try:
    from integrations.adapter import HttpPutAdapter, LocalAdapter, ServiceResult, free_loopback_port
except ImportError:
    from adapter import HttpPutAdapter, LocalAdapter, ServiceResult, free_loopback_port  # type: ignore

DEFAULT_BATCHES = [list(range(1, 9)), list(range(1, 9))]
WRONG_KEY = 999999


@dataclasses.dataclass
class WorkloadSummary:
    name: str
    classification: str
    backend: str
    invariant: str
    raw: ServiceResult
    durable: ServiceResult
    passed: bool


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15)
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


class PaymentLedgerAdapter(LocalAdapter):
    """1. Payment ledger: idempotent charge posting keyed by request_id."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "payment_ledger"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(
                f"CREATE TABLE IF NOT EXISTS charges(id INTEGER {pk}, amount_cents INTEGER NOT NULL)"
            )
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO charges(id, amount_cents) VALUES (?, 500)", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM charges").fetchone()[0])
            return int(
                db.execute("SELECT COUNT(*) FROM charges WHERE id = ?", (request_id,)).fetchone()[0]
            )


class OrderProcessingAdapter(LocalAdapter):
    """2. Order processing: loopback HTTP service backed by disposable SQLite."""

    def __init__(self, host_port: str, db_path: Path):
        self.name = "order_processing"
        self.db_path = db_path
        self._http = HttpPutAdapter(
            host_port=host_port,
            count_fn=self._count_db,
            path_prefix="/orders",
            name=self.name,
        )

    def _count_db(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0])
            return int(
                db.execute("SELECT COUNT(*) FROM orders WHERE id = ?", (request_id,)).fetchone()[0]
            )

    def put(self, request_id: int) -> None:
        self._http.put(request_id)

    def count(self, request_id: Optional[int] = None) -> int:
        return self._http.count(request_id)


@contextlib.contextmanager
def _sqlite_http_server(db_path: Path, table: str, path_prefix: str, durable: bool):
    with contextlib.closing(_connect(db_path)) as db:
        pk = "PRIMARY KEY" if durable else ""
        db.execute(f"CREATE TABLE IF NOT EXISTS {table}(id INTEGER {pk}, payload TEXT)")
        db.commit()

    lock = threading.Lock()
    prefix = path_prefix.rstrip("/") + "/"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_PUT(self):  # noqa: N802
            if not self.path.startswith(prefix):
                self.send_response(404)
                self.end_headers()
                return
            try:
                req_id = int(self.path[len(prefix) :])
            except ValueError:
                self.send_response(400)
                self.end_headers()
                return
            with lock:
                with contextlib.closing(_connect(db_path)) as db:
                    verb = "INSERT OR IGNORE" if durable else "INSERT"
                    db.execute(
                        f"{verb} INTO {table}(id, payload) VALUES (?, ?)",
                        (req_id, f"item-{req_id}"),
                    )
                    db.commit()
            body = json.dumps({"ok": True, "id": req_id}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            return

    port = free_loopback_port()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class TaskQueueAdapter(LocalAdapter):
    """3. Task queue: at-least-once job execution deduplication."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "task_queue"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(f"CREATE TABLE IF NOT EXISTS jobs_done(id INTEGER {pk}, status TEXT)")
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO jobs_done(id, status) VALUES (?, 'ok')", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM jobs_done").fetchone()[0])
            return int(
                db.execute("SELECT COUNT(*) FROM jobs_done WHERE id = ?", (request_id,)).fetchone()[
                    0
                ]
            )


class InventoryReservationAdapter(LocalAdapter):
    """4. Inventory reservation: prevents double-decrement of stock on retry."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "inventory_reservation"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(
                f"CREATE TABLE IF NOT EXISTS reservations(id INTEGER {pk}, qty INTEGER NOT NULL)"
            )
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO reservations(id, qty) VALUES (?, 1)", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM reservations WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


class KVStoreAdapter(LocalAdapter):
    """5. KV store: loopback HTTP key-value write log backed by SQLite."""

    def __init__(self, host_port: str, db_path: Path):
        self.name = "kv_store"
        self.db_path = db_path
        self._http = HttpPutAdapter(
            host_port=host_port,
            count_fn=self._count_db,
            path_prefix="/kv",
            name=self.name,
        )

    def _count_db(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM kv_log").fetchone()[0])
            return int(
                db.execute("SELECT COUNT(*) FROM kv_log WHERE id = ?", (request_id,)).fetchone()[0]
            )

    def put(self, request_id: int) -> None:
        self._http.put(request_id)

    def count(self, request_id: Optional[int] = None) -> int:
        return self._http.count(request_id)


class DistributedLockManagerAdapter(LocalAdapter):
    """6. Distributed lock manager: fencing token dedup per lease acquisition."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "distributed_lock_manager"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(f"CREATE TABLE IF NOT EXISTS leases(id INTEGER {pk}, fence_token INTEGER)")
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            if self.durable:
                db.execute(
                    "INSERT OR IGNORE INTO leases(id, fence_token) VALUES (?, ?)",
                    (request_id, request_id),
                )
            else:
                db.execute(
                    "INSERT INTO leases(id, fence_token) VALUES (?, ?)",
                    (request_id, request_id),
                )
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM leases").fetchone()[0])
            return int(
                db.execute("SELECT COUNT(*) FROM leases WHERE id = ?", (request_id,)).fetchone()[0]
            )


class EventPipelineAdapter(LocalAdapter):
    """7. Event pipeline: consumer sink deduplicating re-delivered events."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "event_pipeline"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(f"CREATE TABLE IF NOT EXISTS events_out(id INTEGER {pk}, stage TEXT)")
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO events_out(id, stage) VALUES (?, 'sink')", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM events_out").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM events_out WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


class CacheInvalidationAdapter(LocalAdapter):
    """8. Cache invalidation: epoch-deduplicated invalidation markers."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "cache_invalidation"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(
                f"CREATE TABLE IF NOT EXISTS invalidations(id INTEGER {pk}, epoch INTEGER NOT NULL)"
            )
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(
                f"{verb} INTO invalidations(id, epoch) VALUES (?, ?)", (request_id, request_id)
            )
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM invalidations").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM invalidations WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


class ReplicatedMetadataAdapter(LocalAdapter):
    """9. Replicated metadata: term/version-keyed metadata apply log."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "replicated_metadata"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(
                f"CREATE TABLE IF NOT EXISTS metadata_log(id INTEGER {pk}, term INTEGER NOT NULL)"
            )
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO metadata_log(id, term) VALUES (?, 1)", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM metadata_log").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM metadata_log WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


class SagaCoordinatorAdapter(LocalAdapter):
    """10. Saga coordinator: idempotent saga step completion log."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "saga_coordinator"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(_connect(db_path)) as db:
            pk = "PRIMARY KEY" if durable else ""
            db.execute(f"CREATE TABLE IF NOT EXISTS saga_steps(id INTEGER {pk}, state TEXT)")
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(_connect(self.db_path)) as db:
            verb = "INSERT OR IGNORE" if self.durable else "INSERT"
            db.execute(f"{verb} INTO saga_steps(id, state) VALUES (?, 'committed')", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(_connect(self.db_path)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM saga_steps").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM saga_steps WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


def _run_sqlite_pair(
    tmp: Path,
    name: str,
    invariant: str,
    factory: Callable[[Path, bool], LocalAdapter],
    batches: List[List[int]],
) -> WorkloadSummary:
    raw_expected = sum(len(b) for b in batches)
    dur_expected = len({item for b in batches for item in b})
    raw_res = factory(tmp / f"{name}_raw.db", False).run_batches(
        batches, mode="raw", expected=raw_expected, wrong_key=WRONG_KEY
    )
    dur_res = factory(tmp / f"{name}_durable.db", True).run_batches(
        batches, mode="durable", expected=dur_expected, wrong_key=WRONG_KEY
    )
    raw_res.notes = "reference_application (local temp SQLite)"
    dur_res.notes = "reference_application (local temp SQLite)"
    return WorkloadSummary(
        name=name,
        classification="reference_application",
        backend="sqlite_temp",
        invariant=invariant,
        raw=raw_res,
        durable=dur_res,
        passed=raw_res.controls_ok and dur_res.controls_ok,
    )


def _run_http_pair(
    tmp: Path,
    name: str,
    table: str,
    path_prefix: str,
    invariant: str,
    adapter_cls,
    batches: List[List[int]],
) -> WorkloadSummary:
    raw_expected = sum(len(b) for b in batches)
    dur_expected = len({item for b in batches for item in b})
    raw_db = tmp / f"{name}_raw.db"
    dur_db = tmp / f"{name}_durable.db"

    with _sqlite_http_server(raw_db, table, path_prefix, durable=False) as hp:
        raw_res = adapter_cls(hp, raw_db).run_batches(
            batches, mode="raw", expected=raw_expected, wrong_key=WRONG_KEY
        )
    with _sqlite_http_server(dur_db, table, path_prefix, durable=True) as hp:
        dur_res = adapter_cls(hp, dur_db).run_batches(
            batches, mode="durable", expected=dur_expected, wrong_key=WRONG_KEY
        )
    raw_res.notes = "reference_application (loopback HTTP + temp SQLite)"
    dur_res.notes = "reference_application (loopback HTTP + temp SQLite)"
    return WorkloadSummary(
        name=name,
        classification="reference_application",
        backend="loopback_http_sqlite_temp",
        invariant=invariant,
        raw=raw_res,
        durable=dur_res,
        passed=raw_res.controls_ok and dur_res.controls_ok,
    )


def run_all(batches: Optional[List[List[int]]] = None) -> dict:
    use_batches = batches or DEFAULT_BATCHES
    t0 = time.monotonic()
    summaries: List[WorkloadSummary] = []

    with tempfile.TemporaryDirectory(prefix="chronos-ref-apps-") as d:
        tmp = Path(d)
        summaries.append(
            _run_sqlite_pair(
                tmp, "payment_ledger", "at_most_once", PaymentLedgerAdapter, use_batches
            )
        )
        summaries.append(
            _run_http_pair(
                tmp,
                "order_processing",
                "orders",
                "/orders",
                "at_most_once",
                OrderProcessingAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_sqlite_pair(tmp, "task_queue", "unique_output", TaskQueueAdapter, use_batches)
        )
        summaries.append(
            _run_sqlite_pair(
                tmp,
                "inventory_reservation",
                "no_double_reserve",
                InventoryReservationAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_http_pair(
                tmp,
                "kv_store",
                "kv_log",
                "/kv",
                "idempotent_put",
                KVStoreAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_sqlite_pair(
                tmp,
                "distributed_lock_manager",
                "fencing_dedup",
                DistributedLockManagerAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_sqlite_pair(
                tmp, "event_pipeline", "exactly_once_sink", EventPipelineAdapter, use_batches
            )
        )
        summaries.append(
            _run_sqlite_pair(
                tmp,
                "cache_invalidation",
                "epoch_dedup",
                CacheInvalidationAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_sqlite_pair(
                tmp,
                "replicated_metadata",
                "monotonic_apply",
                ReplicatedMetadataAdapter,
                use_batches,
            )
        )
        summaries.append(
            _run_sqlite_pair(
                tmp,
                "saga_coordinator",
                "idempotent_step_commit",
                SagaCoordinatorAdapter,
                use_batches,
            )
        )

    passed_count = sum(1 for s in summaries if s.passed)
    failed_count = len(summaries) - passed_count
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)

    return {
        "schema": "chronos.reference_apps/1",
        "classification": "reference_applications_only",
        "disclaimer": (
            "All 10 workloads are local reference applications backed by disposable temporary "
            "SQLite databases and ephemeral loopback HTTP servers. They are NOT independent "
            "external open-source applications."
        ),
        "batches": use_batches,
        "wrong_key": WRONG_KEY,
        "total": len(summaries),
        "passed": passed_count,
        "failed": failed_count,
        "elapsed_ms": elapsed_ms,
        "workloads": [dataclasses.asdict(s) for s in summaries],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 10 local Chronos reference application suites.")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path.")
    args = parser.parse_args()

    result = run_all()
    payload = json.dumps(result, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload + "\n")
    print(
        f"reference_apps: {result['passed']}/{result['total']} passed, "
        f"{result['failed']} failed, {result['elapsed_ms']} ms"
    )
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
