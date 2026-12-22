"""Derive a workload from a verified Chronos bundle, then test real local services."""

import secrets, shutil, socket, collections, contextlib, json, os, sqlite3, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.client import HTTPConnection
import grpc, psycopg, redis


def _find_pg_bin():
    candidates = []
    if os.getenv("CHRONOS_PG_BIN"):
        candidates.append(Path(os.environ["CHRONOS_PG_BIN"]))
    pg_config = shutil.which("pg_config")
    if pg_config:
        try:
            bindir = subprocess.check_output([pg_config, "--bindir"], text=True).strip()
            candidates.append(Path(bindir))
        except OSError:
            pass
    for base in (Path("/opt/homebrew/opt"), Path("/usr/local/opt")):
        if base.is_dir():
            for p in sorted(base.glob("postgresql*"), reverse=True):
                candidates.append(p / "bin")
    which_pg = shutil.which("postgres")
    if which_pg:
        candidates.append(Path(which_pg).parent)
    try:
        import pgserver  # lazy optional import

        candidates.append(Path(pgserver.__file__).parent / "pginstall/bin")
    except ImportError:
        pass
    for c in candidates:
        if (c / "initdb").is_file() and (c / "postgres").is_file():
            return c
    return None


def _find_redis_bin():
    candidates = []
    if os.getenv("CHRONOS_REDIS_BIN"):
        candidates.append(Path(os.environ["CHRONOS_REDIS_BIN"]) / "redis-server")
        candidates.append(Path(os.environ["CHRONOS_REDIS_BIN"]))
    which_r = shutil.which("redis-server")
    if which_r:
        candidates.append(Path(which_r))
    for p in (
        Path("/opt/homebrew/opt/redis/bin/redis-server"),
        Path("/usr/local/opt/redis/bin/redis-server"),
    ):
        candidates.append(p)
    try:
        import redislite  # lazy optional import

        candidates.append(Path(redislite.__file__).parent / "bin/redis-server")
    except ImportError:
        pass
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return c
    return None

root = Path(__file__).resolve().parents[1]
os.chdir(root)
bin_dir = Path(os.environ.get("CARGO_TARGET_DIR", "target")).resolve() / "release"


def workload(d):
    s = json.loads((root / "examples/routes.json").read_text())
    s.update(
        policy="durable",
        routes=[["ledger"]] * 8,
        faults=[
            dict(
                kind="duplicate",
                id=f"copy{i}",
                kind_of_message="hop0",
                attempt=i,
                after_ms=1,
            )
            for i in range(1, 9)
        ],
    )
    file = d / "traffic.json"
    file.write_text(json.dumps(s))
    bundle = d / "trace"

    def cli(*args):
        return json.loads(
            subprocess.check_output([bin_dir / "chronos", "--json", *args])
        )

    check = cli("run", file, "--strict", "--out", bundle)
    replay = cli("replay", bundle, "--verify")
    assert check["digest"] == replay["digest"]
    batches = collections.defaultdict(list)
    for line in (bundle / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        i = event["input"]
        if i["actor"] == "ledger":
            batches[i["ms"]].append(i["attempt"])
    assert list(batches.values()) == [list(range(1, 9))] * 2
    assert event["state"]["outputs"] == 8
    return list(batches.values()), check["digest"]


def exercise(batches, put, read):
    with ThreadPoolExecutor(8) as pool:
        for batch in batches:
            list(pool.map(put, batch))
    return read()


@contextlib.contextmanager
def process(*cmd):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def axum(d, mode, batches):
    file = d / (mode + ".db")
    with process(bin_dir / "chronos-axum", file, mode) as server:
        addr = server.stdout.readline().strip()
        assert addr.startswith("127.0.0.1:")

        def put(k):
            with contextlib.closing(HTTPConnection(addr, timeout=15)) as c:
                c.request("PUT", f"/ledger/{k}")
                r = c.getresponse()
                assert r.status == 200 and int(r.read()) > 0

        def read():
            with contextlib.closing(sqlite3.connect(file)) as db:
                return db.execute("SELECT count(*) FROM ledger").fetchone()[0]

        return exercise(batches, put, read)


def postgres(pg, durable, batches):
    uri = pg
    with psycopg.connect(uri, autocommit=True) as db:
        table = "single_entry" if durable else "raw_entry"
        db.execute(
            f"CREATE TABLE {table}(id integer" + (" PRIMARY KEY)" if durable else ")")
        )

        def put(k):
            with psycopg.connect(uri, connect_timeout=10) as c:
                c.execute(
                    f"INSERT INTO {table} VALUES (%s) ON CONFLICT DO NOTHING", (k,)
                )

        return exercise(
            batches,
            put,
            lambda: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],
        )


def grpc_redis(client, durable, batches):
    key = "unique" if durable else "duplicates"

    def insert(msg, context):
        (client.sadd if durable else client.rpush)(key, msg)
        return msg

    with ThreadPoolExecutor(8) as pool:
        server = grpc.server(pool)
        server.add_generic_rpc_handlers(
            (
                grpc.method_handlers_generic_handler(
                    "Ledger", {"Put": grpc.unary_unary_rpc_method_handler(insert)}
                ),
            )
        )
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
                rpc = channel.unary_unary("/Ledger/Put")

                def put(k):
                    assert rpc(bytes([k]), timeout=10) == bytes([k])

                return exercise(
                    batches,
                    put,
                    lambda: (client.scard if durable else client.llen)(key),
                )
        finally:
            server.stop(0).wait()


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def database(d, pw, binaries):
    port = free_port()
    file = d / "password"
    file.write_text(pw)
    os.chmod(file, 0o600)
    subprocess.run(
        [
            binaries / "initdb",
            "-D",
            d / "pg",
            "--no-locale",
            "--encoding=UTF8",
            "-U",
            "postgres",
            "--auth=scram-sha-256",
            "--pwfile",
            file,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    file.unlink()
    uri = f"postgresql://postgres:{pw}@127.0.0.1:{port}/postgres"
    with process(
        binaries / "postgres",
        "-D",
        d / "pg",
        "-h",
        "127.0.0.1",
        "-p",
        str(port),
        "-c",
        "unix_socket_directories=",
    ) as p:
        for _ in range(150):
            if p.poll() is not None:
                raise RuntimeError("postgres exited")
            try:
                with psycopg.connect(uri, connect_timeout=3):
                    pass
                break
            except psycopg.OperationalError:
                time.sleep(0.05)
        else:
            raise RuntimeError("postgres timed out")
        yield uri


@contextlib.contextmanager
def redis_server(d, pw, binary):
    port = free_port()
    conf = d / "redis.conf"
    conf.write_text(
        f"dir {d}\nbind 127.0.0.1\nport {port}\nrequirepass {pw}\nsave \"\"\n"
    )
    os.chmod(conf, 0o600)
    with process(binary, str(conf)) as p:
        client = redis.Redis(
            host="127.0.0.1", port=port, password=pw, socket_timeout=10
        )
        for _ in range(100):
            if p.poll() is not None:
                raise RuntimeError("redis exited")
            try:
                if client.ping():
                    break
            except redis.ConnectionError:
                time.sleep(0.05)
        assert client.ping()
        try:
            yield client
        finally:
            client.close()
            if conf.exists():
                conf.unlink()


def main():
    import argparse

    if not __debug__:
        raise RuntimeError("Run without -O")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--allow-partial",
        action="store_true",
        help="Run available services and report missing external binaries explicitly as blocked.",
    )
    args = ap.parse_args()
    pg_bin = _find_pg_bin()
    redis_bin = _find_redis_bin()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        batches, digest = workload(d)
        rows = []
        blocked = []
        pw = secrets.token_hex(16)
        # Always run Axum HTTP + SQLite (native Rust + stdlib sqlite3)
        for durable in (False, True):
            mode = "durable" if durable else "raw"
            count = axum(d, mode, batches)
            assert count == (8 if durable else 16), ("axum_http_sqlite", count)
            rows.append(dict(service="axum_http_sqlite", mode=mode, stored=count))

        if pg_bin is None:
            blocked.append(dict(service="postgresql", reason="postgres/initdb binary not found"))
        else:
            with database(d, pw, pg_bin) as pg:
                for durable in (False, True):
                    mode = "durable" if durable else "raw"
                    count = postgres(pg, durable, batches)
                    assert count == (8 if durable else 16), ("postgresql", count)
                    rows.append(dict(service="postgresql", mode=mode, stored=count))

        if redis_bin is None:
            blocked.append(dict(service="grpc_redis", reason="redis-server binary not found"))
        else:
            with redis_server(d, pw, redis_bin) as client:
                for durable in (False, True):
                    mode = "durable" if durable else "raw"
                    count = grpc_redis(client, durable, batches)
                    assert count == (8 if durable else 16), ("grpc_redis", count)
                    rows.append(dict(service="grpc_redis", mode=mode, stored=count))

        order = {"raw": 0, "durable": 1}
        svc_order = {"axum_http_sqlite": 0, "postgresql": 1, "grpc_redis": 2}
        rows.sort(key=lambda r: (order[r["mode"]], svc_order[r["service"]]))
        out = dict(events=digest, batches=batches, results=rows)
        if blocked:
            out["blocked"] = blocked
            print(json.dumps(out, indent=2))
            if not args.allow_partial:
                raise SystemExit(2)
            return
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
