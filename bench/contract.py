"""Strict process, identity and counter checks shared by exploration gates."""

import hashlib
import json
import os
import subprocess

CODES = {"safe": 0, "violation": 1, "inconclusive": 4}
FLAGS = {"bfs": [], "dfs": ["--dfs"], "por": ["--por"], "dpor": ["--dpor"]}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def identity(exe):
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(os.getenv("CHRONOS_EXPECT_SHA256", digest) == digest, "wrong binary")
    return digest


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON fields")
    return result


def decode(proc, name, mode):
    obj = json.loads(proc.stdout, object_pairs_hook=unique)
    require(isinstance(obj, dict), "object required")
    status = obj.get("status")
    require(
        status in CODES and proc.returncode == CODES[status],
        (name, status, proc.returncode),
    )
    require(obj.get("program") == name, "program mismatch")
    require(
        obj.get("strategy") == ("bfs" if mode == "por" else mode), "strategy mismatch"
    )
    if mode != "dpor":
        require(obj.get("por") is (mode == "por"), "POR mismatch")
    unit = "prefixes" if mode == "dpor" else "states"
    for key in [unit, "terminals", "pruned"] + (
        [] if mode == "dpor" else ["transitions", "merged"]
    ):
        require(type(obj.get(key)) is int and obj[key] >= 0, (name, key))
    require(
        obj[unit] > 0 and isinstance(obj.get("witness"), list),
        "empty search or missing witness",
    )
    return obj


def replay(plan, result):
    """Check the witness against the input model independently of the engine."""
    regs = plan["initial"].copy()
    actors = plan["processes"]
    pc = dict.fromkeys(actors, 0)

    def holds(test):
        return all(regs[k] == v for k, v in test.items())

    for event in result["witness"]:
        actor = event["actor"]
        step = actors[actor][pc[actor]]
        require(
            pc[actor] == event["pc"] and step["name"] == event["event"], "wrong action"
        )
        require(holds(step.get("wait", {})), "disabled action")
        if holds(step.get("when", {})):
            regs.update(
                {
                    k: regs[v] if isinstance(v, str) else v
                    for k, v in step.get("set", {}).items()
                }
            )
            for k, v in step.get("add", {}).items():
                regs[k] += v
        pc[actor] += 1
    remaining = [steps[pc[a]] for a, steps in actors.items() if pc[a] < len(steps)]
    reason = next(
        (f"forbidden[{i}]" for i, x in enumerate(plan["forbidden"]) if holds(x)), None
    )
    if (
        reason is None
        and remaining
        and not any(holds(x.get("wait", {})) for x in remaining)
    ):
        reason = "deadlock"
    if reason is None and not remaining and not holds(plan.get("finish", {})):
        reason = "postcondition"
    if reason and reason.startswith("forbidden") and result["strategy"] == "dpor":
        reason = "forbidden"
    require(
        reason and result["reason"] == reason, (plan["name"], reason, result["reason"])
    )


def check(proc, plan, mode):
    result = decode(proc, plan["name"], mode)
    if result["status"] == "violation":
        replay(plan, result)
    return result
