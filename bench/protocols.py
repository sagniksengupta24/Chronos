"""Generate bounded 3-voter election, 2-ballot Paxos, 2PC and lease programs."""

import itertools, json
from pathlib import Path


def step(name, write, when=None, wait=None):
    return dict(name=name, set=write, when=when or {}, wait=wait or {})


def election(broken):
    # One Raft term. Each candidate self-votes. Node C persists its vote through a reboot.
    p = {}
    s = dict(vote=0, restarted=0, leaderA=0, leaderB=0)
    for i, name in enumerate("AB", 1):
        p[name] = [
            step("request vote at C", {"vote": i}, {"vote": 0}),
            step("count majority", {"leader" + name: 1}, {"vote": i}),
        ]
    p["C"] = [step("recover", {"restarted": 1, **({"vote": 0} if broken else {})})]
    return s, p, [dict(leaderA=1, leaderB=1)]


def paxos(broken):
    # Single slot. Each proposer chooses a quorum for prepare and accept.
    # Proposal 1 can only see its own value. Proposal 2 adopts any accepted 1.
    s = {
        k + str(i): 0
        for i in range(3)
        for k in ("promise", "value", "ackA", "ackB", "okA", "okB")
    }
    s.update(chosenA=0, chosenB=0, vB=2)
    p = {}
    for n, actor in enumerate("AB", 1):
        code = []
        for i in map(str, range(3)):
            code.append(
                step(
                    "prepare " + i,
                    {"promise" + i: n, "ok" + actor + i: 1},
                    {"promise" + i: 0} if n == 1 else {},
                )
            )
            if n == 2 and not broken:
                code.append(step("adopt accepted " + i, {"vB": 1}, {"value" + i: 1}))
        for i, j in itertools.combinations("012", 2):
            code.append(
                step(
                    "prepare quorum " + i + j,
                    {"ready" + actor: 1},
                    {"ok" + actor + i: 1, "ok" + actor + j: 1},
                )
            )
        s["ready" + actor] = 0
        for i in map(str, range(3)):
            code.append(
                step(
                    "accept " + i,
                    {"value" + i: 1 if n == 1 else "vB", "ack" + actor + i: 1},
                    {"ready" + actor: 1, "promise" + i: n},
                )
            )
        for i, j in itertools.combinations("012", 2):
            code.append(
                step(
                    "learn " + i + j,
                    {"chosen" + actor: 1 if n == 1 else "vB"},
                    {"ack" + actor + i: 1, "ack" + actor + j: 1},
                )
            )
        p[actor] = code
    return s, p, [dict(chosenA=1, chosenB=2)]


def commit(broken):
    s = dict(voteA=0, voteB=0, decision=0, A=0, B=0, up=1)
    p = {
        i: [
            step("prepare", {f"vote{i}": 1}),
            step("apply decision", {i: "decision"}, wait={"decision": 1}),
            step(
                "recover after coordinator loss",
                {i: 2 if broken and i == "A" else "decision"},
                {"up": 0},
            ),
        ]
        for i in "AB"
    }
    p["coordinator"] = [
        step("log commit", {"decision": 1}, wait={"voteA": 1, "voteB": 1}),
        step("stop", {"up": 0}),
    ]
    return s, p, [dict(A=2, B=1), dict(A=1, B=2)]


def lease(broken):
    s = dict(epoch=0, output=0)
    p = {
        "slow": [
            step("get token", {"epoch": 1}),
            step("late write", {"output": 1}, {} if broken else {"epoch": 1}),
        ],
        "fast": [
            step("expire and renew", {"epoch": 2}, wait={"epoch": 1}),
            step("write", {"output": 2, "done": 1}),
        ],
    }
    s["done"] = 0
    return s, p, [dict(output=1, done=1)]


def generate():
    for name, fn in [
        ("raft-election", election),
        ("paxos-slot", paxos),
        ("two-phase-recovery", commit),
        ("lease-fencing", lease),
    ]:
        for broken in (True, False):
            initial, processes, forbidden = fn(broken)
            yield dict(
                name=name + ("-bad" if broken else "-fixed"),
                initial=initial,
                processes=processes,
                forbidden=forbidden,
            )


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "examples/consensus"
    path.mkdir(exist_ok=True)
    for obj in generate():
        (path / (obj["name"] + ".json")).write_text(json.dumps(obj, indent=2) + "\n")
