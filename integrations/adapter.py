"""Reusable local service adapter contract for Chronos.

Use disposable loopback ports and temporary directories only.
Never point an adapter at a production service or existing user database.
"""

from __future__ import annotations

import contextlib
import dataclasses
import http.client
import socket
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable, List, Optional


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclasses.dataclass
class ServiceResult:
    name: str
    mode: str
    stored: int
    expected: int
    controls_ok: bool
    wrong_key_count: int = 0
    elapsed_ms: float = 0.0
    notes: str = ""


class LocalAdapter:
    """Minimal contract for externally authored local test services.

    Implement `put(request_id: int)` and `count(request_id: Optional[int]) -> int`.
    """

    name: str = "generic"

    def put(self, request_id: int) -> None:
        raise NotImplementedError

    def count(self, request_id: Optional[int] = None) -> int:
        raise NotImplementedError

    def run_batches(
        self,
        batches: Iterable[Iterable[int]],
        mode: str,
        expected: int,
        wrong_key: int = 999999,
        max_workers: int = 8,
    ) -> ServiceResult:
        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for batch in batches:
                list(pool.map(self.put, batch))
        stored = self.count()
        wrong = self.count(wrong_key)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        return ServiceResult(
            name=self.name,
            mode=mode,
            stored=stored,
            expected=expected,
            controls_ok=(stored == expected and wrong == 0),
            wrong_key_count=wrong,
            elapsed_ms=round(elapsed_ms, 2),
        )


class SQLiteAdapter(LocalAdapter):
    """Reference local SQLite adapter supporting raw (duplicate-prone) and durable (idempotent) modes."""

    def __init__(self, db_path: Path, durable: bool):
        self.name = "sqlite"
        self.db_path = db_path
        self.durable = durable
        with contextlib.closing(sqlite3.connect(self.db_path)) as db:
            if durable:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY)"
                )
            else:
                db.execute("CREATE TABLE IF NOT EXISTS ledger(id INTEGER)")
            db.commit()

    def put(self, request_id: int) -> None:
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=15)) as db:
            if self.durable:
                db.execute(
                    "INSERT OR IGNORE INTO ledger(id) VALUES (?)", (request_id,)
                )
            else:
                db.execute("INSERT INTO ledger(id) VALUES (?)", (request_id,))
            db.commit()

    def count(self, request_id: Optional[int] = None) -> int:
        with contextlib.closing(sqlite3.connect(self.db_path, timeout=15)) as db:
            if request_id is None:
                return int(db.execute("SELECT COUNT(*) FROM ledger").fetchone()[0])
            return int(
                db.execute(
                    "SELECT COUNT(*) FROM ledger WHERE id = ?", (request_id,)
                ).fetchone()[0]
            )


class HttpPutAdapter(LocalAdapter):
    """Generic HTTP PUT adapter against a loopback test server."""

    def __init__(
        self,
        host_port: str,
        count_fn: Callable[[Optional[int]], int],
        path_prefix: str = "/ledger",
        name: str = "http",
    ):
        self.name = name
        self.host_port = host_port
        self.count_fn = count_fn
        self.path_prefix = path_prefix.rstrip("/")

    def put(self, request_id: int) -> None:
        with contextlib.closing(http.client.HTTPConnection(self.host_port, timeout=15)) as c:
            c.request("PUT", f"{self.path_prefix}/{request_id}")
            resp = c.getresponse()
            body = resp.read()
            if resp.status != 200 or not body:
                raise RuntimeError(f"HTTP PUT failed: {resp.status} {body!r}")

    def count(self, request_id: Optional[int] = None) -> int:
        return self.count_fn(request_id)


@contextlib.contextmanager
def managed_process(*cmd: str, env=None):
    """Spawn a disposable local process and guarantee cleanup on exit."""
    proc = subprocess.Popen(
        list(cmd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
