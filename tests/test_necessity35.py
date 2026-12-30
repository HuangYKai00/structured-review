"""用独立的合成借用决策验证逐项撤销与豁免检查。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from necessity import necessity


def borrow(state, number):
    # 从实际条件作决定，读回新增的记录，不直接回填计划预期。
    ledger = []
    flags = state["required"]
    allowed = flags["已登记"] and (flags["已培训"] or state["exception"] == "导师陪同")
    if allowed:
        ledger.append("新增借用记录")
    return dict(input=deepcopy(state), reached=True, allowed=allowed, writes=ledger, evidence=f"借用日志#{number}")


class NecessityTests(unittest.TestCase):
    def setUp(self):
        text = (SKILL / "references/necessity.md").read_text("utf8").split("```json")
        self.spec, self.partial = [json.loads(s.split("```")[0]) for s in text[1:]]
        self.plan = necessity(self.spec)
        self.drop = "柜台/drop/已培训"
        self.reverse = "柜台/except/导师陪同/drop/已培训"
        self.limited = "柜台/except/导师陪同/drop/已登记"

    def run_all(self):
        rows = {k: borrow(c["input"], i) for i, (k, c) in enumerate(self.plan["cases"].items())}
        self.spec["run"] = dict(plan=self.plan["plan"], version=self.spec["version"], results=rows)
        return rows

    def test_plan(self):
        self.assertFalse(self.plan["ready"])
        self.assertFalse(self.plan["executed"])
        self.assertEqual(len(self.plan["cases"]), 12)
        for key, case in self.plan["cases"].items():
            flags = case["input"]["required"]
            self.assertEqual(sum(not x for x in flags.values()), int("/drop/" in key))
        self.assertEqual(self.plan["cases"][self.reverse]["controls"], ["柜台/except/导师陪同/normal", self.drop])

    def test_example_incomplete(self):
        self.partial["run"]["plan"] = self.plan["plan"]
        out = necessity(dict(self.spec, **self.partial))
        self.assertFalse(out["ready"])
        self.assertEqual(out["results"][self.reverse]["direct"], "通过")

    def test_independent_results(self):
        self.run_all()
        before = deepcopy(self.spec)
        out = necessity(self.spec)
        self.assertEqual(before, self.spec)
        self.assertTrue(out["ready"])
        self.assertFalse(out["executed"])

    def test_no_exception(self):
        self.spec["exceptions"] = {}
        self.plan = necessity(self.spec)
        self.assertEqual(len(self.run_all()), 6)
        self.assertTrue(necessity(self.spec)["ready"])

    def test_overbroad_or_ignored_exception(self):
        for key, allowed, writes in ((self.limited, True, ["新增借用记录"]), (self.reverse, False, [])):
            self.run_all()[key].update(allowed=allowed, writes=writes)
            out = necessity(self.spec)
            self.assertFalse(out["ready"])
            self.assertEqual(out["results"][key]["status"], "失败")

    def test_unexpected_side_effect(self):
        self.run_all()[self.drop]["writes"].append("额外扣费")
        out = necessity(self.spec)
        self.assertFalse(out["ready"])
        self.assertEqual(out["results"][self.drop]["status"], "失败")
        self.assertEqual(out["results"][self.reverse]["status"], "对照失效")

    def test_failed_control(self):
        self.run_all()["柜台/normal"]["writes"].clear()
        out = necessity(self.spec)
        self.assertFalse(out["ready"])
        self.assertEqual(out["results"][self.reverse]["status"], "对照失效")
        self.assertEqual(out["results"][self.drop]["direct"], "通过")
        self.assertEqual(out["results"]["自助机/normal"]["status"], "通过")

    def test_missing_or_unreachable(self):
        rows = self.run_all()
        del rows[self.drop]
        rows[self.limited] = dict(reached=False, evidence="轨迹#8")
        out = necessity(self.spec)
        self.assertFalse(out["ready"])
        self.assertEqual(out["results"][self.drop]["status"], "待验证")
        self.assertEqual(out["results"][self.limited]["status"], "不可达")

    def test_uncontrolled_conditions(self):
        for value in (False, 1):
            self.run_all()[self.drop]["input"]["required"]["已登记"] = value
            out = necessity(self.spec)
            self.assertFalse(out["ready"])
            self.assertEqual(out["results"][self.drop]["status"], "初态不符")

    def test_stale_plan_version_basis(self):
        self.run_all()
        for field in ("version", "plan"):
            altered = deepcopy(self.spec)
            altered["run"][field] = "旧值"
            with self.assertRaises(ValueError):
                necessity(altered)
        self.spec["exceptions"]["导师陪同"]["basis"] = "新条款"
        with self.assertRaises(ValueError):
            necessity(self.spec)

    def test_fake_or_conflicting_observation(self):
        for change in (dict(evidence="通过"), dict(evidence="借用日志 #0"), dict(evidence="待执行"),
                       dict(allowed=0), dict(expect=True), dict(writes=None), dict(reached=1)):
            self.run_all()[self.drop].update(change)
            with self.assertRaises(ValueError):
                necessity(self.spec)

    def test_invalid_plan(self):
        for change in (dict(required=None), dict(entries=["a/a"]), dict(required=[]), dict(expected="全部放行"),
                       dict(entries=list(map(str, range(700)))), dict(required=["同名", "同名"])):
            with self.assertRaises(ValueError):
                necessity(dict(self.spec, **change))
        for item in (dict(waive=[], basis="第2条"), dict(waive=["未知条件"], basis="第2条"),
                     dict(waive=["已登记"], basis="未记录"), dict(waive=["已培训"], basis="第2条", allowed=False)):
            with self.assertRaises(ValueError):
                necessity(dict(self.spec, exceptions={"陪同": item}))


if __name__ == "__main__":
    unittest.main()
