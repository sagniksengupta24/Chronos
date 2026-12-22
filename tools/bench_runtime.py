"""Interleave matched binaries, check complete campaign outcomes, retain raw samples."""

import argparse, hashlib, json, os, platform, random, statistics, subprocess, tempfile, time, sys, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from contract import identity, require


def measure(cmd):
    # wait4 returns per-child maximum resident set size, without cumulative
    # RUSAGE_CHILDREN or polling RSS. File-backed streams avoid pipe deadlocks.
    if not hasattr(os, "wait4"):
        t = time.monotonic()
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=1800)
        return proc, time.monotonic() - t, None
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        start = time.monotonic()
        child = subprocess.Popen(cmd, cwd=ROOT, stdout=stdout, stderr=stderr)
        try:
            # The blocking wait is bounded by a watchdog in the parent.
            import threading

            expired = threading.Event()

            def timeout():
                expired.set()
                try:
                    child.kill()
                except ProcessLookupError:
                    pass

            timer = threading.Timer(1800, timeout)
            timer.daemon = True
            timer.start()
            try:
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
            finally:
                timer.cancel()
                timer.join()
            if expired.is_set():
                raise subprocess.TimeoutExpired(cmd, 1800)
            elapsed = time.monotonic() - start
            stdout.seek(0)
            stderr.seek(0)
            rss = (
                usage.ru_maxrss
                if platform.system() == "Darwin"
                else usage.ru_maxrss * 1024
            )
            return (
                subprocess.CompletedProcess(
                    cmd, child.returncode, stdout.read(), stderr.read()
                ),
                elapsed,
                rss,
            )
        finally:
            if child.returncode is None:
                child.kill()
                child.wait()


def stats(xs):
    s = sorted(xs)
    med = statistics.median(xs)
    result = dict(
        raw_s=xs,
        trials=len(xs),
        median_s=med,
        min_s=min(s),
        max_s=max(s),
        sd_s=statistics.pstdev(s),
    )
    for q, n in ((90, 100), (95, 100), (99, 1000)):
        if len(s) >= n:
            result[f"p{q}_s"] = s[(q * len(s) + 99) // 100 - 1]
    rng = random.Random(42)
    boot = sorted(statistics.median(rng.choices(xs, k=len(xs))) for _ in range(1000))
    result["bootstrap_median_ci95_s"] = [boot[24], boot[974]]
    return result


def validate(obj, n, rc):
    keys = ["passed", "violations", "inconclusive"]
    require(
        obj["runs"] == n
        and obj["seed"] == "42"
        and obj["format"] == "chronos.campaign/1",
        "campaign identity",
    )
    require(
        all(type(obj[k]) == int and obj[k] >= 0 for k in keys)
        and sum(obj[k] for k in keys) == n,
        "campaign accounting",
    )
    require(
        rc == (4 if obj["inconclusive"] else 1 if obj["violations"] else 0),
        "exit mismatch",
    )
    require(obj["inconclusive"] < n, "no conclusive outcomes")
    return {k: obj[k] for k in keys}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=10)
    p.add_argument("--latency", type=int, default=100)
    p.add_argument("--campaign-runs", type=int, default=10000)
    p.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4, 6, 8])
    p.add_argument("--baseline", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    require(
        a.trials >= 1 and a.latency >= 1 and min(a.workers) > 0, "positive sample sizes"
    )
    bins = {
        "candidate": Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")).resolve()
        / "release/chronos"
    }
    if a.baseline:
        bins["baseline"] = a.baseline.resolve()
    digests = {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in bins.items()}
    identity(bins["candidate"])
    rng = random.Random(602)
    results = {k: dict(binary_sha256=digests[k], campaign_workers={}) for k in bins}
    lat = {k: [] for k in bins}
    for t in range(a.latency + 5):
        for k in rng.sample(list(bins), len(bins)):
            proc, wall, _ = measure(
                [bins[k], "check", "examples/retry.json", "--expect", "at_most_once"]
            )
            require(proc.returncode == 0, "check failed")
            if t >= 5:
                lat[k].append(wall)
    for k in bins:
        results[k]["process_start_and_check"] = stats(lat[k])
    digest = None
    with tempfile.TemporaryDirectory() as td:
        for jobs in a.workers:
            samples = {k: [] for k in bins}
            rss = {k: [] for k in bins}
            for t in range(a.trials):
                for k in rng.sample(list(bins), len(bins)):
                    out = Path(td) / f"{k}-{jobs}-{t}"
                    proc, wall, peak = measure(
                        [
                            bins[k],
                            "--json",
                            "test",
                            "examples/campaign.json",
                            "--jobs",
                            str(jobs),
                            "--runs",
                            str(a.campaign_runs),
                            "--seed",
                            "42",
                            "--out",
                            out,
                        ]
                    )
                    data = (out / "campaign.json").read_bytes()
                    counts = validate(
                        json.loads(data), a.campaign_runs, proc.returncode
                    )
                    got = hashlib.sha256(data).hexdigest()
                    if digest is None:
                        digest = got
                    require(got == digest, "campaign digest divergence")
                    samples[k].append(wall)
                    if peak:
                        rss[k].append(peak)
            for k in bins:
                m = stats(samples[k])
                sec = m["median_s"]
                n = a.campaign_runs
                m.update(
                    counts=counts,
                    peak_rss_bytes=max(rss[k], default=None),
                    effective_workers=min(jobs, (n + 999) // 1000),
                    runs_s=n / sec,
                    conclusive_s=(n - counts["inconclusive"]) / sec,
                    inconclusive_fraction=counts["inconclusive"] / n,
                    passes_s=counts["passed"] / sec,
                    violations_s=counts["violations"] / sec,
                )
                results[k]["campaign_workers"][jobs] = m
    for k in bins:
        require(
            hashlib.sha256(bins[k].read_bytes()).hexdigest() == digests[k],
            "binary changed",
        )
    report = json.dumps(
        dict(
            platform=platform.platform(),
            runs=a.campaign_runs,
            campaign_sha256=digest,
            measurements=results,
        ),
        indent=2,
    )
    if a.out:
        a.out.write_text(report)
    print(report)


if __name__ == "__main__":
    main()
