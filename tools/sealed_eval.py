"""Commit/reveal challenger protocol for candidate-bound generated checks.
An evaluator, not the candidate author, must own the secret for independent credit.
The local gate is explicitly a self-executed rehearsal.
"""

import argparse
import hashlib
import json
import os
import random
import secrets
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
from contract import replay, require, unique
from dpor_adversarial import gen, rename
from holdout_v2 import oracle

BIN = (
    Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "target")).resolve()
    / "release/chronos"
)
RELEASE = "0.9.0-rc.1"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def canon(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def read(p):
    return json.loads(p.read_text(), object_pairs_hook=unique)


def write(p, obj):
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(canon(obj))
        f.flush()
        os.fsync(f.fileno())


def source_tree():
    exclude = {
        ".git",
        ".venv",
        "__pycache__",
        "target",
        "runs",
        "node_modules",
        ".ruff_cache",
    }
    paths = [
        p
        for p in ROOT.rglob("*")
        if p.is_file() and not set(p.relative_to(ROOT).parts) & exclude
    ]
    return sha(
        json.dumps(
            sorted((str(p.relative_to(ROOT)), sha(p.read_bytes())) for p in paths)
        ).encode()
    )


def pin(each):
    require(100 <= each <= 5000, "challenge bounds")
    require(
        subprocess.check_output([BIN, "--version"], text=True).strip()
        == "chronos " + RELEASE,
        "release",
    )
    return dict(
        format="chronos.challenge-candidate/1",
        release=RELEASE,
        source_tree=source_tree(),
        binary_sha256=sha(BIN.read_bytes()),
        each=each,
        contract_sha256=sha((ROOT / "bench/dpor_adversarial.py").read_bytes()),
    )


def commit(candidate):
    require(
        candidate["format"] == "chronos.challenge-candidate/1"
        and 100 <= candidate["each"] <= 5000,
        "candidate",
    )
    secret = dict(
        candidate_sha256=sha(canon(candidate)),
        seed=secrets.randbits(63),
        nonce=secrets.token_hex(32),
    )
    public = dict(
        format="chronos.challenge-commit/1",
        candidate_sha256=secret["candidate_sha256"],
        commitment=sha(canon(secret)),
    )
    return public, secret


def matches(candidate, public, secret):
    require(
        set(secret) == {"candidate_sha256", "seed", "nonce"}
        and type(secret["seed"]) is int
        and 0 <= secret["seed"] < 2**63
        and len(secret["nonce"]) == 64,
        "secret schema",
    )
    require(
        public
        == {
            "format": "chronos.challenge-commit/1",
            "candidate_sha256": sha(canon(candidate)),
            "commitment": sha(canon(secret)),
        }
        and secret["candidate_sha256"] == public["candidate_sha256"],
        "commitment mismatch",
    )


def corpus(seed, each):
    rng = random.Random(seed)
    counts = Counter()
    seen = set()
    out = []
    for i in range(each * 80):
        p = gen(rng, i)
        sig = sha(
            json.dumps(
                {k: v for k, v in p.items() if k != "name"}, sort_keys=True
            ).encode()
        )
        if sig in seen:
            continue
        seen.add(sig)
        expected = oracle(p)
        if counts[expected] >= each:
            continue
        counts[expected] += 1
        out.append(dict(id=sig, plan=p, expected=expected))
        if len(out) == each * 2:
            break
    require(len(out) == each * 2, "corpus insufficient")
    return out


def verify(out, digest=None, tree=None):
    candidate, public, secret = [
        read(out / name)
        for name in ("candidate.json", "commitment.json", "reveal.json")
    ]
    matches(candidate, public, secret)
    require(
        candidate["binary_sha256"] == (digest or sha(BIN.read_bytes()))
        and candidate["source_tree"] == (tree or source_tree()),
        "candidate identity",
    )
    each = candidate["each"]
    require(
        100 <= each <= 5000
        and candidate["contract_sha256"]
        == sha((ROOT / "bench/dpor_adversarial.py").read_bytes()),
        "contract identity",
    )
    raw = out / "challenge/corpus.json"
    plans = read(raw)
    require(plans == corpus(secret["seed"], each), "sealed corpus regeneration")
    byid = {x["id"]: x for x in plans}
    left = {(i, m) for i in byid for m in ("original", "renamed")}
    for line in (out / "challenge/cases.jsonl").read_text().splitlines():
        row = json.loads(line, object_pairs_hook=unique)
        key = (row["id"], row["mode"])
        left.remove(key)
        item = byid[row["id"]]
        plan = rename(item["plan"]) if row["mode"] == "renamed" else item["plan"]
        expected = item["expected"]
        r = row["result"]
        require(
            r["status"] == row["expected"] == expected
            and r["program"] == plan["name"]
            and r["strategy"] == "dpor",
            "challenge verdict",
        )
        if expected == "violation":
            replay(plan, r)
        if row["mode"] == "original":
            b = row["bfs"]
            require(
                b["status"] == expected
                and b["strategy"] == "bfs"
                and b["program"] == plan["name"],
                "BFS verdict",
            )
            if expected == "violation":
                replay(plan, b)
    require(not left, "missing raw challenge")
    summary = read(out / "challenge/summary.json")
    require(
        summary["binary_sha256"] == candidate["binary_sha256"]
        and summary["seed"] == secret["seed"]
        and summary["corpus_sha256"] == sha(raw.read_bytes())
        and summary["tested"] == {"original": each * 2, "renamed": each * 2}
        and summary["bfs_checks"] == each * 2,
        "summary",
    )
    return dict(
        binary_sha256=candidate["binary_sha256"],
        source_tree=candidate["source_tree"],
        commitment=public["commitment"],
        cases=each * 2,
        verdict_checks=each * 6,
        corpus_sha256=summary["corpus_sha256"],
        independent_evaluator_verified=False,
    )


def evaluate(candidate, public, secret, out):
    require(candidate == pin(candidate["each"]), "candidate changed")
    matches(candidate, public, secret)
    out.mkdir(parents=True, exist_ok=False)
    for name, x in [
        ("candidate.json", candidate),
        ("commitment.json", public),
        ("reveal.json", secret),
    ]:
        write(out / name, x)
    subprocess.run(
        [
            sys.executable,
            ROOT / "bench/dpor_adversarial.py",
            "--seed",
            str(secret["seed"]),
            "--each",
            str(candidate["each"]),
            "--dir",
            out / "challenge",
        ],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return verify(out)


def main():
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="action", required=True)
    a = s.add_parser("pin")
    a.add_argument("path", type=Path)
    a.add_argument("--each", type=int, default=1000)
    a = s.add_parser("commit")
    a.add_argument("candidate", type=Path)
    a.add_argument("public", type=Path)
    a.add_argument("secret", type=Path)
    a = s.add_parser("evaluate")
    a.add_argument("candidate", type=Path)
    a.add_argument("public", type=Path)
    a.add_argument("secret", type=Path)
    a.add_argument("out", type=Path)
    a = s.add_parser("verify")
    a.add_argument("out", type=Path)
    a = s.add_parser("gate")
    a.add_argument("out", type=Path)
    a.add_argument("--each", type=int, default=500)
    a = p.parse_args()
    if a.action == "pin":
        write(a.path, pin(a.each))
    elif a.action == "commit":
        public, secret = commit(read(a.candidate))
        write(a.secret, secret)
        write(a.public, public)
    elif a.action == "evaluate":
        print(
            json.dumps(
                evaluate(read(a.candidate), read(a.public), read(a.secret), a.out)
            )
        )
    elif a.action == "verify":
        print(json.dumps(verify(a.out)))
    else:
        candidate = pin(a.each)
        public, secret = commit(candidate)
        try:
            matches(candidate, public, dict(secret, seed=(secret["seed"] + 1) % 2**63))
        except ValueError as error:
            require(str(error) == "commitment mismatch", "unexpected rejection")
        else:
            raise RuntimeError("tampered reveal accepted")
        print(json.dumps(evaluate(candidate, public, secret, a.out)))


if __name__ == "__main__":
    main()
