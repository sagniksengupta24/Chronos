"""Audit and execute every runnable fixture in `bench/incidents.json`.

Strictly preserves honest fidelity labels:
- modeled_abstraction
- simplified_analogue
- live_integration_analogue
- live_crash_recovery
- catalog_reference_only
"""

from __future__ import annotations

import argparse, sys, functools
from contract import require, identity
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
INCIDENTS_PATH = ROOT / "bench" / "incidents.json"


def _find_chronos_bin(explicit: Optional[Path]) -> tuple[Path, bool]:
    """Return (binary_path, is_fallback_candidate)."""
    if explicit is not None:
        return explicit.resolve(), False
    candidates = [
        (ROOT.parent / "work" / "next-target" / "release" / "chronos", False),
        (ROOT / "target" / "release" / "chronos", False),
        (ROOT.parent / "work" / "candidate-target" / "release" / "chronos", True),
    ]
    for path, is_fallback in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return path, is_fallback
    raise FileNotFoundError("No built chronos release binary found.")


def _run_json(cmd: List[str]) -> tuple[int, Dict[str, Any], str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    raw = proc.stdout.strip()
    if raw:
        try:
            return proc.returncode, json.loads(raw), proc.stderr.strip()
        except json.JSONDecodeError:
            pass
    return proc.returncode, {}, (proc.stderr.strip() or raw)


def run_incident(
    inc: Dict[str, Any], chronos_bin: Path, tmp_dir: Path
) -> Dict[str, Any]:
    inc_id = inc["id"]
    fidelity = inc["fidelity"]
    artifact = inc.get("chronos_artifact")
    control = inc.get("control")

    entry: Dict[str, Any] = {
        "id": inc_id,
        "system": inc["system"],
        "invariant": inc["invariant"],
        "fidelity": fidelity,
        "chronos_artifact": artifact,
        "control": control,
        "reference": inc.get("reference"),
        "status": "unknown",
        "bad_result": None,
        "fixed_result": None,
        "notes": "",
    }

    if fidelity == "catalog_reference_only" or not artifact:
        entry["status"] = "catalog_only"
        entry["notes"] = "Reference-only catalog entry; no executable Chronos fixture."
        return entry

    artifact_path = ROOT / artifact
    if not artifact_path.exists():
        entry["status"] = "fail"
        entry["notes"] = f"Missing artifact file: {artifact}"
        return entry

    # Case 1: Explore pair (examples/consensus/* or examples/protocols/*)
    if artifact.startswith(
        ("examples/consensus/", "examples/incidents/", "examples/protocols/")
    ):
        control_path = ROOT / str(control) if control else None
        if not control_path or not control_path.exists():
            entry["status"] = "fail"
            entry["notes"] = f"Missing control file: {control}"
            return entry
        bad_rc, bad_data, bad_err = _run_json(
            [str(chronos_bin), "explore", "--por", "--json", str(artifact_path)]
        )
        fix_rc, fix_data, fix_err = _run_json(
            [str(chronos_bin), "explore", "--por", "--json", str(control_path)]
        )
        entry["bad_result"] = {
            "rc": bad_rc,
            "strategy": bad_data.get("strategy"),
            "por": bad_data.get("por"),
            "status": bad_data.get("status"),
            "reason": bad_data.get("reason"),
            "states": bad_data.get("states"),
            "pruned": bad_data.get("pruned"),
        }
        entry["fixed_result"] = {
            "rc": fix_rc,
            "strategy": fix_data.get("strategy"),
            "por": fix_data.get("por"),
            "status": fix_data.get("status"),
            "reason": fix_data.get("reason"),
            "states": fix_data.get("states"),
            "pruned": fix_data.get("pruned"),
        }
        bad_ok = bad_rc == 1 and bad_data.get("status") == "violation"
        fix_ok = fix_rc == 0 and fix_data.get("status") == "safe"
        expected = "postcondition" if inc_id == "INC-08" else "forbidden[0]"
        if bad_ok and fix_ok and bad_data.get("reason") == expected:
            entry["status"] = "pass"
        else:
            entry["status"] = "fail"
            entry["notes"] = (
                f"bad={bad_data.get('status')} ({bad_err}), fixed={fix_data.get('status')} ({fix_err})"
            )
        return entry

    # Case 2: Scenario run pair (examples/retry.json, queue.json, partition.json, routes.json)
    if artifact.startswith("examples/") and control == "policy=durable":
        bad_bundle = tmp_dir / f"{inc_id}.volatile.bundle"
        fix_bundle = tmp_dir / f"{inc_id}.durable.bundle"
        bad_rc, bad_data, bad_err = _run_json(
            [
                str(chronos_bin),
                "run",
                "--json",
                "--policy",
                "volatile",
                "--out",
                str(bad_bundle),
                str(artifact_path),
            ]
        )
        fix_rc, fix_data, fix_err = _run_json(
            [
                str(chronos_bin),
                "run",
                "--json",
                "--policy",
                "durable",
                "--out",
                str(fix_bundle),
                str(artifact_path),
            ]
        )
        entry["bad_result"] = {
            "rc": bad_rc,
            "status": bad_data.get("status"),
            "reason": bad_data.get("reason"),
            "count": bad_data.get("count"),
            "digest": bad_data.get("digest"),
        }
        entry["fixed_result"] = {
            "rc": fix_rc,
            "status": fix_data.get("status"),
            "reason": fix_data.get("reason"),
            "count": fix_data.get("count"),
            "digest": fix_data.get("digest"),
        }
        bad_ok = bad_rc == 1 and bad_data.get("status") == "violation"
        fix_ok = fix_rc == 0 and fix_data.get("status") == "pass"
        if bad_ok and fix_ok and bad_data.get("reason") == inc["invariant"]:
            entry["status"] = "pass"
        else:
            entry["status"] = "fail"
            entry["notes"] = (
                f"bad={bad_data.get('status')} ({bad_err}), fixed={fix_data.get('status')} ({fix_err})"
            )
        return entry

    env = dict(os.environ, CARGO_TARGET_DIR=str(chronos_bin.parent.parent))
    try:
        if inc_id in ("INC-13", "INC-14"):
            live = run_live(chronos_bin)
            service = "postgresql" if inc_id == "INC-13" else "grpc_redis"
            values = {
                x["mode"]: x["stored"]
                for x in live["results"]
                if x["service"] == service
            }
            require(values == {"raw": 16, "durable": 8}, values)
            entry.update(
                status="pass",
                bad_result=values["raw"],
                fixed_result=values["durable"],
                events=live["events"],
            )
        elif inc_id == "INC-15":
            rows = json.loads(
                subprocess.check_output(
                    [
                        "cargo",
                        "run",
                        "--locked",
                        "--release",
                        "--manifest-path",
                        "research/Cargo.toml",
                        "--bin",
                        "compare",
                    ],
                    cwd=ROOT,
                    env=env,
                    timeout=900,
                )
            )
            require(
                rows == json.loads((ROOT / "validation/comparison.json").read_text()),
                "comparison mismatch",
            )
            counts = {
                r["durable"]: r["process_kill_sqlite"] for r in rows if r.get("reboot")
            }
            require(counts == {False: 2, True: 1}, counts)
            entry.update(
                status="pass", bad_result=counts[False], fixed_result=counts[True]
            )
        elif inc_id == "INC-24":
            result = subprocess.check_output(
                [
                    "cargo",
                    "test",
                    "--release",
                    "--locked",
                    "-p",
                    "chronos-cli",
                    "--test",
                    "hardening",
                    "incident_24_torn_flush_and_normal_control",
                    "--",
                    "--exact",
                ],
                cwd=ROOT,
                env=env,
                text=True,
                timeout=600,
            )
            require("1 passed" in result, result)
            entry.update(status="pass", notes=result)
        else:
            entry.update(status="blocked", notes="missing dispatch")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        entry.update(status="fail", notes=str(exc))
    return entry


@functools.lru_cache(None)
def run_live(binary):
    require(
        binary.name == "chronos" and binary.parent.name == "release",
        "expected release/chronos",
    )
    env = dict(os.environ, CARGO_TARGET_DIR=str(binary.parent.parent))
    result = json.loads(
        subprocess.check_output(
            [sys.executable, "integrations/live.py"], env=env, cwd=ROOT, timeout=180
        )
    )
    require(
        result == json.loads((ROOT / "validation/live.json").read_text()),
        "live control mismatch",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit and run Chronos incident fixtures."
    )
    parser.add_argument(
        "--bin", type=Path, default=None, help="Path to chronos release binary."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "runs" / "incidents-results.json",
        help="Path to write JSON results.",
    )
    parser.add_argument("--exploratory", action="store_true")
    args = parser.parse_args()
    if not args.exploratory:
        require(args.bin and args.bin.is_file(), "strict mode requires --bin")
    run_live.cache_clear()

    chronos_bin, is_fallback = _find_chronos_bin(args.bin)
    digest = identity(chronos_bin)
    catalog = json.loads(INCIDENTS_PATH.read_text())
    incidents = catalog["incidents"]

    require(
        sorted(i["id"] for i in incidents) == [f"INC-{i:02}" for i in range(1, 26)],
        "missing or duplicate incident",
    )
    t0 = time.monotonic()
    results: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="chronos-incidents-") as d:
        tmp_dir = Path(d)
        for inc in incidents:
            results.append(run_incident(inc, chronos_bin, tmp_dir))

    status_counts = Counter(r["status"] for r in results)
    fidelity_counts = Counter(r["fidelity"] for r in results)
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)

    require(identity(chronos_bin) == digest, "changed executable")
    report = {
        "binary_sha256": digest,
        "strict": not args.exploratory,
        "schema": "chronos.incidents.results/1",
        "chronos_bin": str(chronos_bin),
        "used_candidate_fallback": is_fallback,
        "total": len(results),
        "status_counts": {
            "pass": status_counts.get("pass", 0),
            "fail": status_counts.get("fail", 0),
            "blocked": status_counts.get("blocked", 0),
            "catalog_only": status_counts.get("catalog_only", 0),
        },
        "fidelity_counts": dict(sorted(fidelity_counts.items())),
        "elapsed_ms": elapsed_ms,
        "note": (
            "Fidelity labels are preserved strictly from bench/incidents.json. "
            "No modeled abstraction or simplified analogue is reported as an exact "
            "historical external reproduction."
        ),
        "incidents": results,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")

    sc = report["status_counts"]
    print(
        f"incidents: total={report['total']} pass={sc['pass']} fail={sc['fail']} "
        f"blocked={sc['blocked']} catalog_only={sc['catalog_only']} "
        f"(fallback_bin={is_fallback}, {elapsed_ms} ms)"
    )
    return 0 if sc["fail"] == 0 and (args.exploratory or sc["pass"] == 25) else 1


if __name__ == "__main__":
    raise SystemExit(main())
