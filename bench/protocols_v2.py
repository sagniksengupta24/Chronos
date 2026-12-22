"""Generate and verify expanded v2 bounded consensus protocol pairs.

Generates broken/fixed pairs in examples/consensus/v2-*.json for:
  1. Multi-term Raft leader election + log replication (2 terms, 3 voters)
  2. Multi-ballot Paxos prepare/accept/value adoption (3 acceptors, 2 proposers, learner)
  3. 2PC durable prepare/commit/abort + recovery (2 participants, coordinator log)
  4. Lease fencing with clock skew + stale writer (storage fencing token)

Every JSON conforms strictly to Chronos Plan schema (no extra unknown fields).
Bounds and assumptions are documented in examples/consensus/V2-BOUNDS.md.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "examples" / "consensus"


def step(name: str, write: dict, when: dict | None = None, wait: dict | None = None) -> dict:
    return {"name": name, "set": write, "when": when or {}, "wait": wait or {}}


def raft_v2(broken: bool) -> dict:
    """Bounded 2-term Raft leader election + log replication on 3 nodes (A, A2, B, C)."""
    initial = {
        "voteT1C": 0,
        "termC": 0,
        "voteT2C": 0,
        "leaderA": 0,
        "leaderA2": 0,
        "leaderB": 0,
        "logA": 0,
        "logA2": 0,
        "logB": 0,
        "hasLogB": 0,
        "logC": 0,
        "ackA": 0,
        "ackB": 0,
        "commitA": 0,
        "commitB": 0,
        "valB": 2,
        "restarted": 0,
    }
    proc_a = [
        step("request_vote_t1_at_C", {"voteT1C": 1, "termC": 1}, when={"voteT1C": 0, "termC": 0}),
        step("become_leader_A_t1", {"leaderA": 1}, when={"voteT1C": 1}),
        step("append_entry_A_t1", {"logA": 1}, when={"leaderA": 1}),
        step("replicate_to_C_t1", {"logC": 1, "ackA": 1}, when={"leaderA": 1, "termC": 1}),
        step("commit_A_t1", {"commitA": 1}, when={"logA": 1, "ackA": 1}),
    ]
    proc_a2 = [
        step("request_vote_t1_A2_at_C", {"voteT1C": 2, "termC": 1}, when={"voteT1C": 0, "termC": 0}),
        step("become_leader_A2_t1", {"leaderA2": 1}, when={"voteT1C": 2}),
        step("append_entry_A2_t1", {"logA2": 3}, when={"leaderA2": 1}),
    ]
    proc_b = [
        step("request_vote_t2_at_C", {"voteT2C": 1, "termC": 2}, when={"voteT2C": 0}),
        step("become_leader_B_t2", {"leaderB": 1}, when={"voteT2C": 1}),
    ]
    if not broken:
        proc_b.append(step("adopt_committed_from_C", {"valB": 1}, when={"leaderB": 1, "logC": 1}))
    proc_b.extend([
        step("append_entry_B_t2", {"logB": "valB", "hasLogB": 1}, when={"leaderB": 1}),
        step("replicate_to_C_t2", {"logC": "valB", "ackB": 1}, when={"leaderB": 1, "termC": 2}),
        step("commit_B_t2", {"commitB": "valB"}, when={"hasLogB": 1, "ackB": 1}),
    ])
    proc_c = [
        step(
            "crash_and_recover_C",
            {"restarted": 1, **({"voteT1C": 0, "termC": 0} if broken else {})},
        )
    ]
    return {
        "name": "v2-raft-election-log-" + ("bad" if broken else "fixed"),
        "initial": initial,
        "processes": {"A": proc_a, "A2": proc_a2, "B": proc_b, "C": proc_c},
        "forbidden": [
            {"leaderA": 1, "leaderA2": 1},
            {"commitA": 1, "commitB": 2},
        ],
    }


def paxos_v2(broken: bool) -> dict:
    """Bounded single-slot Paxos with prepare, promise, value adoption, accept, and learner."""
    initial: dict[str, int] = {
        f"{k}{i}": 0
        for i in range(3)
        for k in ("promise", "accVal", "ackA", "ackB", "okA", "okB")
    }
    initial.update(readyA=0, readyB=0, vB=2, decidedA=0, decidedB=0, learned=0)
    procs: dict[str, list[dict]] = {}
    for ballot, actor in ((1, "A"), (2, "B")):
        code: list[dict] = []
        for i in map(str, range(3)):
            code.append(
                step(
                    f"prepare_{i}",
                    {f"promise{i}": ballot, f"ok{actor}{i}": 1},
                    when={f"promise{i}": 0} if ballot == 1 else {},
                )
            )
            if ballot == 2 and not broken:
                code.append(step(f"adopt_from_{i}", {"vB": 1}, when={f"accVal{i}": 1}))
        for i, j in itertools.combinations("012", 2):
            code.append(
                step(
                    f"prepare_quorum_{i}{j}",
                    {f"ready{actor}": 1},
                    when={f"ok{actor}{i}": 1, f"ok{actor}{j}": 1},
                )
            )
        for i in map(str, range(3)):
            code.append(
                step(
                    f"accept_{i}",
                    {f"accVal{i}": 1 if ballot == 1 else "vB", f"ack{actor}{i}": 1},
                    when={f"ready{actor}": 1, f"promise{i}": ballot},
                )
            )
        for i, j in itertools.combinations("012", 2):
            code.append(
                step(
                    f"decide_{i}{j}",
                    {f"decided{actor}": 1 if ballot == 1 else "vB"},
                    when={f"ack{actor}{i}": 1, f"ack{actor}{j}": 1},
                )
            )
        procs[actor] = code
    procs["L"] = [
        step("learn_A", {"learned": "decidedA"}, when={"decidedA": 1}),
        step("learn_B", {"learned": "decidedB"}, when={"decidedB": 2}),
    ]
    return {
        "name": "v2-paxos-multi-ballot-" + ("bad" if broken else "fixed"),
        "initial": initial,
        "processes": procs,
        "forbidden": [{"decidedA": 1, "decidedB": 2}],
    }


def two_phase_v2(broken: bool) -> dict:
    """Bounded 2PC with durable prepare, commit/abort decision log, and recovery."""
    initial = {
        "voteA": 0,
        "voteB": 0,
        "logA": 0,
        "logB": 0,
        "coordLog": 0,
        "decision": 0,
        "up": 1,
        "outA": 0,
        "outB": 0,
    }
    proc_a = [
        step("prepare_A_yes", {"voteA": 1, "logA": 1}, when={"voteA": 0}),
        step("apply_decision_A", {"outA": "decision"}, wait={"decision": 1}),
        step(
            "recover_A_after_coord_loss",
            {"outA": 2 if broken else "coordLog"},
            when={"up": 0, "logA": 1},
        ),
    ]
    proc_b = [
        step("prepare_B_yes", {"voteB": 1, "logB": 1}, when={"voteB": 0}),
        step("apply_decision_B", {"outB": "decision"}, wait={"decision": 1}),
        step(
            "recover_B_after_coord_loss",
            {"outB": "coordLog"},
            when={"up": 0, "logB": 1},
        ),
    ]
    coord = [
        step("durable_log_commit", {"coordLog": 1, "decision": 1}, wait={"voteA": 1, "voteB": 1}),
        step("coord_crash", {"up": 0}),
    ]
    return {
        "name": "v2-two-phase-abort-recovery-" + ("bad" if broken else "fixed"),
        "initial": initial,
        "processes": {"A": proc_a, "B": proc_b, "coordinator": coord},
        "forbidden": [
            {"outA": 1, "outB": 2},
            {"outA": 2, "outB": 1},
        ],
    }


def lease_fencing_v2(broken: bool) -> dict:
    """Bounded lease fencing with clock skew and stale writer rejected by fencing token."""
    initial = {
        "clockA": 0,
        "clockB": 0,
        "leaseToken": 0,
        "storageFence": 0,
        "skew": 0,
        "out": 0,
        "doneB": 0,
    }
    proc_a = [
        step("acquire_lease_t1", {"leaseToken": 1, "storageFence": 1, "clockA": 1}),
        step("gc_pause_clock_skew", {"skew": 1}),
        step(
            "stale_write_A",
            {"out": 1},
            when={} if broken else {"storageFence": 1},
        ),
    ]
    proc_b = [
        step("observe_expiry_renew_t2", {"leaseToken": 2, "storageFence": 2, "clockB": 2}, wait={"leaseToken": 1}),
        step("fenced_write_B", {"out": 2, "doneB": 1}, when={"storageFence": 2}),
    ]
    return {
        "name": "v2-lease-fencing-skew-" + ("bad" if broken else "fixed"),
        "initial": initial,
        "processes": {"stale_writer": proc_a, "new_owner": proc_b},
        "forbidden": [{"out": 1, "doneB": 1}],
    }


def generate() -> list[dict]:
    plans = []
    for fn in (raft_v2, paxos_v2, two_phase_v2, lease_fencing_v2):
        for broken in (True, False):
            plans.append(fn(broken))
    return plans


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", type=Path, default=None)
    ap.add_argument("--budget", type=int, default=100000)
    ap.add_argument("--write-only", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    plans = generate()
    written = []
    for plan in plans:
        out_path = OUT_DIR / f"{plan['name']}.json"
        out_path.write_text(json.dumps(plan, indent=2) + "\n")
        written.append(out_path)

    if args.write_only:
        print(json.dumps({"generated": [p.name for p in written]}, indent=2))
        return

    exe = (
        args.exe.resolve()
        if args.exe
        else Path(os.environ.get("CARGO_TARGET_DIR", str(ROOT / "target"))).resolve()
        / "release"
        / "chronos"
    )
    if not exe.is_file():
        raise SystemExit(f"Chronos binary not found at {exe}")

    results = []
    failed = False
    for path in written:
        expected = "violation" if path.stem.endswith("-bad") else "safe"
        proc = subprocess.run(
            [str(exe), "--json", "explore", str(path), "--budget", str(args.budget)],
            capture_output=True,
            timeout=30,
        )
        obj = json.loads(proc.stdout)
        ok = obj["status"] == expected and proc.returncode == int(expected == "violation")
        if not ok:
            failed = True
        results.append(
            {
                "name": path.stem,
                "expected": expected,
                "status": obj["status"],
                "states": obj.get("states", 0),
                "pruned": obj.get("pruned", 0),
                "passed": ok,
            }
        )

    print(json.dumps({"protocols_v2": results, "all_passed": not failed}, indent=2))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
