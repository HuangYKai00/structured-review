"""三版回放。状态机实跑，覆盖正确返回值背后的重复写入。"""
import json
import sys
import unittest
from pathlib import Path
from copy import deepcopy

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from repair_guard import repair_guard


def run(spec, version, broken):
    results = {}
    for key, case in spec["cases"].items():
        user, state = case["input"]
        allowed = state == "未确认"
        writes = ["确认" + user] if allowed or key in broken else []
        actual = dict(allowed=allowed, state="已确认" if allowed else state, writes=writes)
        results[key] = dict(reached=True, actual=actual, evidence=version + "日志#" + key)
    return dict(version=version, plan=repair_guard(spec)["plan"], results=results)


class ProtectionTests(unittest.TestCase):
    def setUp(self):
        text = (SKILL / "references/repair-guard.md").read_text("utf8")
        self.spec = json.loads(text.split("```json")[1].split("```")[0])
        self.raw = run(self.spec, "源码1", {"再次提交"})
        self.ok = run(self.spec, "源码2", set())
        self.new = run(self.spec, "源码3", {"已取消"})
        self.data = dict(self.spec, baseline=self.raw, candidate=self.ok)

    def test_plan_only(self):
        self.assertFalse(repair_guard(self.spec)["ready"])
        self.assertFalse(repair_guard(dict(self.spec, baseline=self.raw))["ready"])

    def test_success(self):
        self.assertTrue(repair_guard(self.data)["ready"])

    def test_hidden_write(self):
        out = repair_guard(dict(self.data, candidate=self.new))
        self.assertFalse(out["ready"])
        self.assertEqual(out["results"]["已取消"]["change"], "疑似回归")

    def test_recurrence(self):
        bad = dict(self.raw, version="源码3")
        out = repair_guard(dict(self.data, previous=self.ok, candidate=bad))
        self.assertEqual(out["results"]["再次提交"]["change"], "复发")
        self.assertFalse(out["ready"])

    def test_controls(self):
        self.assertFalse(repair_guard(dict(self.data, baseline=self.new))["ready"])
        altered = dict(self.raw, version="另一个版本")
        altered["results"]["已取消"] = self.new["results"]["已取消"]
        self.assertFalse(repair_guard(dict(self.data, baseline=altered))["ready"])

    def test_missing(self):
        self.ok["results"]["首次提交"]["reached"] = False
        del self.ok["results"]["再次提交"]
        self.assertFalse(repair_guard(self.data)["ready"])

    def test_drift(self):
        self.data["cases"]["首次提交"]["input"][0] = "乙"
        self.assertRaises(ValueError, repair_guard, self.data)

    def test_duplicate(self):
        spec = deepcopy(self.spec)
        spec["cases"]["再次提交"]["input"] = spec["cases"]["已取消"]["input"]
        self.assertRaises(ValueError, repair_guard, spec)
        self.assertRaises(ValueError, repair_guard, dict(self.data, previous=self.ok))

    def test_direction_and_type(self):
        row = self.spec["cases"]["首次提交"]["expect"]
        for value in (False, 1):
            row["allowed"] = value
            self.assertRaises(ValueError, repair_guard, self.spec)

    def test_bad_proof(self):
        self.ok["results"]["已取消"]["evidence"] = "待验证"
        self.assertRaises(ValueError, repair_guard, self.data)

    def test_reused_observation(self):
        rows = self.ok["results"]
        rows["已取消"]["evidence"] = " " + rows["首次提交"]["evidence"]
        self.assertRaises(ValueError, repair_guard, self.data)

    def test_both_cli_examples(self):
        import subprocess
        for doc, action in (("necessity", "necessity"), ("repair-guard", "protect")):
            text = (SKILL / f"references/{doc}.md").read_text("utf8")
            payload = text.split("```json")[1].split("```")[0]
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", SKILL / "scripts/review.py", action, "-"],
                                    input=payload, encoding="utf8", capture_output=True, check=True,
                                    cwd=SKILL, timeout=15)
            out = json.loads(result.stdout)
            self.assertFalse(out["ready"] or out["executed"])
            self.assertEqual(len(out["plan"]), 64)
