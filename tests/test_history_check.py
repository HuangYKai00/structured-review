"""历史清单不能从本轮成功日志反推。"""
from pathlib import Path
import runpy
import json
import subprocess
import sys
import tempfile
import unittest

reconcile = runpy.run_path(str(Path(__file__).resolve().parents[1]
                               / "structured-review/scripts/history_check.py"))["reconcile"]


class HistoryCheck(unittest.TestCase):
    def test_cli(self):
        entry = Path(__file__).resolve().parents[1] / "structured-review/scripts/review.py"
        with tempfile.TemporaryDirectory() as work:
            request = Path(work) / "cases.json"
            request.write_text(json.dumps(dict(expected=["a"], before={"a": "pass"},
                                               after={"a": "fail"})), encoding="utf8")
            run = subprocess.run([sys.executable, "-B", "-X", "utf8", entry,
                                  "history-check", request.name], cwd=work,
                                 capture_output=True, encoding="utf8", timeout=15)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["regressed"], ["a"])
            self.assertEqual(list(Path(work).iterdir()), [request])

    def test_partial_suite(self):
        cases = [str(i) for i in range(20)]
        old = dict.fromkeys(cases, "pass")
        result = reconcile(cases, old, dict.fromkeys(cases[:16] + ["额外"], "pass"))
        self.assertEqual((result["executed"], result["required"]), (16, 20))
        self.assertEqual(result["extra"], ["额外"])
        self.assertEqual(list(result["gaps"]), cases[16:])
        self.assertEqual(result["failed"], [])

    def test_independent_properties(self):
        old = dict(a="pass", b="pass", c="fail", d="fail")
        result = reconcile(list(old), old, dict(a="pass", b="fail", c="pass", d="fail"))
        for key, name in zip(old, ["kept", "regressed", "repaired", "still_failed"]):
            self.assertEqual(result[name], [key])
        self.assertEqual(result["failed"], ["b", "d"])

    def test_failed_without_baseline_and_uncertain_runs(self):
        result = reconcile(list("abcde"), {}, dict(a="fail", b="flaky", c="skip", d="unknown"))
        self.assertEqual(result["executed"], 1)
        self.assertEqual(result["failed"], ["a"])
        self.assertFalse(result["regressed"])
        self.assertEqual(result["gaps"]["e"]["after"], "missing")
        self.assertEqual(len(result["gaps"]), 5)

    def test_bad_input(self):
        for cases, log in [(["a", "a"], {}), ([" "], {}), (["a"], {"a": True})]:
            with self.assertRaises(ValueError):
                reconcile(cases, {}, log)
