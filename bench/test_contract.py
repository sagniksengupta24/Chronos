import unittest, json, subprocess, sys, os, tempfile
from pathlib import Path
from contract import decode, identity, replay
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from bench_runtime import validate


class Regression(unittest.TestCase):
    def setUp(self):
        self.good = dict(
            program="p",
            strategy="bfs",
            por=False,
            status="safe",
            states=2,
            transitions=1,
            merged=0,
            pruned=0,
            terminals=1,
            witness=[],
        )

    def read(self, obj, rc=0):
        return decode(
            subprocess.CompletedProcess([], rc, json.dumps(obj).encode()), "p", "bfs"
        )

    def test_invalid(self):
        self.read(self.good)
        for change in [
            dict(status="inconclusive"),
            dict(strategy="dfs"),
            dict(program="q"),
            dict(status="unknown"),
            dict(states=-1),
            dict(merged=True),
            dict(terminals="0"),
            dict(pruned=None),
            dict(por=True),
            dict(witness=None),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read(self.good | change)
        for rc in [-9, 4, 1, 99]:
            with self.assertRaises(ValueError):
                self.read(self.good, rc)
        for data in [b"", b"{", b"{}", b"[]", b'{"status":"safe","status":"safe"}']:
            with self.assertRaises(ValueError):
                decode(subprocess.CompletedProcess([], 0, data), "p", "bfs")

    def test_binary(self):
        with (
            patch.dict(os.environ, CHRONOS_EXPECT_SHA256="bad"),
            self.assertRaises(ValueError),
        ):
            identity(Path(__file__))

    def test_campaign(self):
        data = dict(
            seed="42",
            runs=4,
            format="chronos.campaign/1",
            inconclusive=1,
            violations=2,
            passed=1,
        )
        validate(data, 4, 4)
        for delta, rc in [
            ({}, 0),
            ({"passed": 0}, 4),
            ({"violations": -1, "passed": 4}, 4),
            ({"inconclusive": 4, "passed": 0, "violations": 0}, 4),
        ]:
            with self.assertRaises(ValueError):
                validate(data | delta, 4, rc)

    def test_false_witness(self):
        with self.assertRaises(ValueError):
            replay(
                dict(name="p", initial={"x": 0}, processes={}, forbidden=[{"x": 1}]),
                dict(witness=[], reason="forbidden[0]", strategy="bfs"),
            )

    def test_engines(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            exe = base / "release/chronos"
            exe.parent.mkdir()
            env = dict(os.environ, CARGO_TARGET_DIR=tmp)
            env.pop("CHRONOS_EXPECT_SHA256", None)
            for status, code in [("inconclusive", 4), ("safe", 0), ("violation", 1)]:
                exe.write_text(f"""#!/usr/bin/env python3
import sys,json
p=json.load(open(sys.argv[3]))
print(json.dumps(dict(program=p["name"],strategy="dpor" if "--dpor" in sys.argv else "dfs" if "--dfs" in sys.argv else "bfs",por="--por" in sys.argv,status="{status}",states=2,prefixes=3,terminals=1,pruned=0,merged=0,transitions=1,witness=[],reason="forbidden")))
sys.exit({code})
""")
                exe.chmod(0o700)
                for script in ["holdout_eval", "holdout_v2"]:
                    out = base / (script + status + ".json")
                    r = subprocess.run(
                        [
                            sys.executable,
                            ROOT / f"bench/{script}.py",
                            "--min-each",
                            "2",
                            "--out",
                            out,
                        ],
                        env=env,
                        capture_output=True,
                        timeout=20,
                    )
                    self.assertNotEqual(r.returncode, 0, r.stdout)
                    if status == "inconclusive":
                        report = json.loads(out.read_text())
                        for m in report.get("modes", {"v1": report}).values():
                            self.assertEqual(m["inconclusive"]["fraction"], 1)


if __name__ == "__main__":
    unittest.main()
