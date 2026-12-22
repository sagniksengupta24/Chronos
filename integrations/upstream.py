"""Local upstream retry workloads. Uses only ephemeral state and loopback."""

import argparse, asyncio, base64, hashlib, json, os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from live import workload, free_port, bin_dir
import nats

NAMES = [
    "etcd",
    "nats-server",
    "meilisearch",
    "qdrant",
    "typesense-server",
    "pushgateway",
    "alertmanager",
    "victoria-metrics-prod",
    "restic",
    "git",
]


def need(x, msg):
    if not x:
        raise RuntimeError(msg)


def wait(fn):
    for _ in range(200):
        if fn():
            return
        time.sleep(0.05)
    raise TimeoutError("timeout waiting for condition")


def ready(p, port):
    need(p.poll() is None, "server exited")
    try:
        with socket.create_connection(("127.0.0.1", port), 0.25):
            return True
    except OSError:
        return False


async def stream(url, sets):
    nc = await nats.connect("nats://" + url, allow_reconnect=False)
    try:
        js = nc.jetstream()
        results = []
        for name, ids in sets.items():
            await js.add_stream(name=name, subjects=[name])
            for x in ids:
                await js.publish(name, b"event", headers={"Nats-Msg-Id": str(x)})
            results.append((await js.stream_info(name)).state.messages)
        return results
    finally:
        await nc.close()


def run(name, exe, d, batches):
    env = dict(
        PATH=os.environ["PATH"],
        HOME=str(d),
        GOMAXPROCS="2",
        RAYON_NUM_THREADS="2",
        TOKIO_WORKER_THREADS="2",
    )
    port = free_port()
    host = f"127.0.0.1:{port}"
    url = "http://" + host
    sets = dict(
        control=batches[0],
        raw=[i * 100 + x for i, b in enumerate(batches) for x in b],
        keyed=sum(batches, []),
    )

    def command(*args, data=None):
        return subprocess.check_output(
            [exe, *args],
            cwd=d,
            env=env,
            input=data,
            timeout=60,
            stderr=subprocess.STDOUT,
        )

    if name == "git":
        env.update(GIT_CONFIG_NOSYSTEM="1")
        command("init", "--bare", "repo")
        oid = (
            command("-C", "repo", "hash-object", "-w", "--stdin", data=b"event")
            .decode()
            .strip()
        )
        counts = []
        for mode, ids in sets.items():
            for i in ids:
                command("-C", "repo", "update-ref", f"refs/jobs/{mode}/{i}", oid)
            counts.append(
                len(
                    command(
                        "-C", "repo", "for-each-ref", f"refs/jobs/{mode}/"
                    ).splitlines()
                )
            )
        return counts
    if name == "restic":
        env.update(
            RESTIC_PASSWORD=os.urandom(16).hex(), RESTIC_REPOSITORY=str(d / "repo")
        )
        command("init", "--repository-version=2")
        counts = []
        for mode, ids in sets.items():
            directory = d / mode
            directory.mkdir()
            for i in ids:
                (directory / str(i)).write_bytes(b"event")
            command("backup", "--quiet", str(directory))
            command("restore", "latest", "--target", str(d / "verify"))
            counts.append(
                len(list((d / "verify" / str(directory).lstrip("/")).iterdir()))
            )
        return counts
    if name == "etcd":
        peer = f"http://127.0.0.1:{free_port()}"
        flags = [
            "--listen-client-urls",
            url,
            "--advertise-client-urls",
            url,
            "--listen-peer-urls",
            peer,
            "--initial-advertise-peer-urls",
            peer,
            "--initial-cluster",
            "default=" + peer,
        ]
    if name == "nats-server":
        flags = ["-js", "-a", "127.0.0.1", "-p", str(port), "-sd", str(d)]
    if name == "meilisearch":
        flags = ["--http-addr", host, "--no-analytics"]
    if name == "qdrant":
        env.update(
            QDRANT__SERVICE__HOST="127.0.0.1",
            QDRANT__SERVICE__HTTP_PORT=str(port),
            QDRANT__SERVICE__GRPC_PORT=str(free_port()),
            QDRANT__SERVICE__MAX_WORKERS="2",
        )
        flags = ["--disable-telemetry"]
    if name == "typesense-server":
        flags = [
            "--api-address",
            "127.0.0.1",
            "--api-port",
            str(port),
            "--peering-address",
            "127.0.0.1",
            "--peering-port",
            str(free_port()),
            "--data-dir",
            str(d),
            "--api-key",
            "chronos-local",
            "--thread-pool-size",
            "2",
        ]
    if name == "pushgateway":
        flags = ["--web.listen-address=" + host]
    if name == "alertmanager":
        (d / "config.yml").write_text(
            "route:\n  receiver: local\nreceivers:\n- name: local\n"
        )
        flags = [
            "--web.listen-address=" + host,
            "--cluster.listen-address=",
            "--config.file=config.yml",
        ]
    if name == "victoria-metrics-prod":
        flags = [
            "-httpListenAddr=" + host,
            "-storageDataPath=" + str(d / "data"),
        ]
    client = build_opener(ProxyHandler({}))

    def call(path, body=None, method=None, raw=False):
        h = {
            "Content-Type": "text/plain"
            if isinstance(body, str)
            else "application/json"
        }
        if name == "typesense-server":
            h["X-TYPESENSE-API-KEY"] = "chronos-local"
        data = (
            None
            if body is None
            else (body if isinstance(body, str) else json.dumps(body)).encode()
        )
        with client.open(
            Request(url + path, data=data, method=method, headers=h), timeout=10
        ) as response:
            content = response.read()
            return content.decode() if raw or not content else json.loads(content)

    with (d / "server.log").open("wb") as log:
        p = subprocess.Popen([exe, *flags], cwd=d, env=env, stdout=log, stderr=log)
        try:
            wait(lambda: ready(p, port))
            if name == "nats-server":
                return asyncio.run(stream(host, sets))
            if name == "typesense-server":

                def healthy():
                    try:
                        return call("/health")["ok"]
                    except OSError:
                        return False

                wait(healthy)
            counts = []
            for mode, ids in sets.items():
                if name == "etcd":
                    enc = lambda x: base64.b64encode(x.encode()).decode()
                    for x in ids:
                        call(
                            "/v3/kv/put",
                            dict(key=enc(mode + str(x)), value=enc("event")),
                        )
                    count = int(
                        call(
                            "/v3/kv/range",
                            dict(key=enc(mode), range_end=enc(mode + "~")),
                        )["count"]
                    )
                if name == "meilisearch":
                    task = call(
                        f"/indexes/{mode}/documents?primaryKey=id",
                        [dict(id=x, event=True) for x in ids],
                    )
                    wait(
                        lambda: (
                            call("/tasks/" + str(task["taskUid"]))["status"]
                            == "succeeded"
                        )
                    )
                    count = call(f"/indexes/{mode}/stats")["numberOfDocuments"]
                if name == "qdrant":
                    path = "/collections/" + mode
                    call(path, dict(vectors=dict(size=1, distance="Dot")), "PUT")
                    for x in ids:
                        call(
                            path + "/points?wait=true",
                            dict(points=[dict(id=x, vector=[1.0])]),
                            "PUT",
                        )
                    count = call(path + "/points/count", dict(exact=True))["result"][
                        "count"
                    ]
                if name == "typesense-server":
                    call(
                        "/collections",
                        dict(name=mode, fields=[dict(name="event", type="string")]),
                    )
                    for x in ids:
                        call(
                            f"/collections/{mode}/documents?action=upsert",
                            dict(id=str(x), event="ok"),
                        )
                    count = call("/collections/" + mode)["num_documents"]
                if name == "pushgateway":
                    for x in ids:
                        call(
                            f"/metrics/job/{mode}/key/{x}",
                            "retry_event 1\n",
                            "PUT",
                            True,
                        )
                    count = sum(
                        line.startswith("retry_event{") and f'job="{mode}"' in line
                        for line in call("/metrics", raw=True).splitlines()
                    )
                if name == "alertmanager":
                    for x in ids:
                        call(
                            "/api/v2/alerts",
                            [dict(labels=dict(alertname=mode, key=str(x)))],
                            raw=True,
                        )
                    count = sum(
                        a["labels"]["alertname"] == mode for a in call("/api/v2/alerts")
                    )
                if name == "victoria-metrics-prod":
                    for x in ids:
                        call(
                            "/api/v1/import/prometheus",
                            f'{mode}{{key="{x}"}} 1\n',
                            raw=True,
                        )
                    call("/internal/force_flush", raw=True)
                    count = len(call("/api/v1/series?match[]=" + mode)["data"])
                counts.append(count)
            return counts
        except Exception:
            print(
                (d / "server.log").read_text(errors="replace")[-600:], file=sys.stderr
            )
            raise
        finally:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apps", nargs="+", choices=NAMES, default=NAMES)
    args = ap.parse_args()
    if not __debug__:
        raise RuntimeError("workload generation requires normal Python")
    with tempfile.TemporaryDirectory() as td:
        batches, digest = workload(Path(td))
    ok = True
    for name in args.apps:
        row = dict(
            name=name,
            events=digest,
            cli_sha256=hashlib.sha256((bin_dir / "chronos").read_bytes()).hexdigest(),
        )
        try:
            exe = Path(shutil.which(name) or name).resolve()
            row["sha256"] = hashlib.sha256(exe.read_bytes()).hexdigest()
            with tempfile.TemporaryDirectory() as d:
                counts = run(name, exe, Path(d), batches)
            row.update(control=counts[0], raw=counts[1], keyed=counts[2])
            need(counts == [8, 16, 8], counts)
            row["status"] = "pass"
        except Exception as exc:
            row.update(status="failed", error=str(exc))
            ok = False
        print(json.dumps(row), flush=True)
    sys.exit(int(not ok))
