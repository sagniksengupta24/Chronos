"""Record and compare reproducible Chronos runs across environments."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "chronos.replay-matrix/1"
WORKERS = (1, 2, 4)
CAMPAIGNS = {42: 4, 20261221: 1}
BRANCH = {"baseline": "violation", "branch": "pass", "verified": True}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(binary: Path, label: str):
    def cli(code, *args):
        result = subprocess.run(
            [binary, "--json", *args], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        if result.returncode != code:
            raise RuntimeError(f"unexpected exit {result.returncode} from {args[0]}: {result.stderr}")
        return json.loads(result.stdout)

    fixtures = ROOT / "validation"
    frozen = json.loads((fixtures / "digests.json").read_text())
    replays = {}
    for name, digest in sorted(frozen.items()):
        report = cli(0, "replay", fixtures / "demo" / name, "--verify")
        if report.get("verified") is not True or report.get("digest") != digest:
            raise ValueError(f"frozen replay mismatch: {name}")
        replays[name] = report
    branch = cli(0, "regress", fixtures / "branch.json")
    if branch != BRANCH:
        raise ValueError("unexpected branch control outcome")

    campaigns = {}
    with tempfile.TemporaryDirectory(prefix="chronos-replay-matrix-") as tmp:
        for seed, exit_code in CAMPAIGNS.items():
            for workers in WORKERS:
                out = Path(tmp) / f"{seed}-{workers}"
                cli(exit_code, "test", "examples/campaign.json", "--seed", str(seed),
                    "--runs", "2000", "--jobs", str(workers), "--out", out)
                digest = sha256(out / "campaign.json")
                if campaigns.setdefault(str(seed), digest) != digest:
                    raise ValueError(f"worker count changed campaign output: seed {seed}")

    return {
        "schema": SCHEMA,
        "label": label,
        "platform": {"os": platform.system(), "arch": platform.machine()},
        "revision": os.getenv("GITHUB_SHA"),
        "binary_sha256": sha256(binary),
        "source_lock_sha256": sha256(ROOT / "Cargo.lock"),
        "source_manifest_sha256": sha256(ROOT / "SHA256SUMS"),
        "suite_sha256": sha256(Path(__file__)),
        "worker_counts": list(WORKERS),
        "evidence": {"replays": replays, "branch": branch, "campaigns": campaigns},
    }


def compare(paths: list[Path]):
    if len(paths) < 2:
        raise ValueError("comparison requires at least two receipts")
    reports = [json.loads(path.read_text()) for path in paths]
    labels = [report["label"] for report in reports]
    if len(set(labels)) != len(labels) or any(not label for label in labels):
        raise ValueError("each receipt needs a distinct nonempty label")
    expected_replays = json.loads((ROOT / "validation/digests.json").read_text())
    expected_metadata = {
        "schema": SCHEMA,
        "source_lock_sha256": sha256(ROOT / "Cargo.lock"),
        "source_manifest_sha256": sha256(ROOT / "SHA256SUMS"),
        "suite_sha256": sha256(Path(__file__)),
        "worker_counts": list(WORKERS),
    }
    for path, report in zip(paths, reports):
        for key, expected in expected_metadata.items():
            if report.get(key) != expected:
                raise ValueError(f"{path}: incompatible {key}")
        evidence = report["evidence"]
        replays = evidence["replays"]
        if set(replays) != set(expected_replays) or set(evidence["campaigns"]) != set(map(str, CAMPAIGNS)):
            raise ValueError(f"{path}: incomplete receipt")
        for name, digest in expected_replays.items():
            if replays[name].get("verified") is not True or replays[name].get("digest") != digest:
                raise ValueError(f"{path}: replay mismatch for {name}")
        if evidence["branch"] != BRANCH:
            raise ValueError(f"{path}: unexpected branch control outcome")
        if report.get("revision") != reports[0].get("revision"):
            raise ValueError(f"{path}: different source revision")
        for key in ("replays", "branch", "campaigns"):
            if evidence[key] != reports[0]["evidence"][key]:
                raise ValueError(f"{path}: divergent {key}")
    return {
        "status": "matched",
        "labels": labels,
        "platforms": [report["platform"] for report in reports],
        "replays": len(expected_replays),
        "campaigns": len(CAMPAIGNS),
        "worker_counts": list(WORKERS),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("record")
    default_bin = Path(os.getenv("CARGO_TARGET_DIR", ROOT / "target")) / "release/chronos"
    collect.add_argument("--bin", type=Path, default=default_bin)
    collect.add_argument("--label", required=True)
    collect.add_argument("--out", type=Path, required=True)
    check = commands.add_parser("compare")
    check.add_argument("receipts", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "record":
            report = record(args.bin.resolve(), args.label)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x") as stream:
                json.dump(report, stream, indent=2, sort_keys=True)
                stream.write("\n")
        else:
            report = compare(args.receipts)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
