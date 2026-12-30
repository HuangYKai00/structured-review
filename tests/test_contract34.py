"""规则执行与逐步差异，不以脚本生成的计划代替实跑。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from contract_checks import contracts, observe


def run(case):
    # 一个可实际执行的去重计数器，每条路径从空集开始。
    seen, values = set(), []
    for action in case["steps"]:
        if action == "提交":
            seen.add(int(case["input"]))
        else:
            seen.clear()
        values.append(sum(seen))
    return dict(actual=values, evidence="计数器读回 " + case["entry"])


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.s = dict(rule="重复提交仅计一次", entries=["按钮", "快捷键"],
                      paths={"连续": ["提交", "提交"], "重置": ["提交", "清空"]},
                      variants={"normal": dict(input=1, expect={"连续": [1, 1], "重置": [1, 0]}),
                                "同值": dict(input="1", relation="same"),
                                "改值": dict(input=2, relation="change", expect={"连续": [2, 2], "重置": [2, 0]})})

    def pair(self):
        self.s["baseline"] = observe(self.s, "v1", run)
        self.s["candidate"] = observe(self.s, "v2", run)
        return self.s["baseline"]["results"], self.s["candidate"]["results"]

    def test_product_and_plan(self):
        r = contracts(self.s)
        self.assertFalse(r["ready"])
        self.assertEqual(len(r["cases"]), 12)
        self.s["entries"].reverse()
        self.assertEqual(set(r["cases"]), set(contracts(self.s)["cases"]))
        self.s["baseline"] = observe(self.s, "v1", run)
        self.assertTrue(contracts(self.s)["ready"])

    def test_compare(self):
        a, b = self.pair()
        ka, kb, kc = ["按钮/连续/改值", "快捷键/重置/同值", "按钮/重置/改值"]
        b[ka]["actual"] = [2, 4]
        a[kb]["actual"] = [False, 0]
        a[kc]["actual"] = b[kc]["actual"] = [2, 2]
        r = contracts(self.s)
        self.assertFalse(r["ready"])
        self.assertEqual(r["changes"][ka], "疑似回归")
        self.assertEqual(r["changes"][kb], "改善")
        self.assertEqual(r["changes"][kc], "仍失败")
        self.assertEqual(r["candidate"]["results"][ka]["prefix"], ["提交", "提交"])
        self.assertEqual(r["baseline"]["results"][kb]["prefix"], ["提交"])

    def test_bad_control(self):
        a, b = self.pair()
        del a["按钮/连续/normal"]
        b["快捷键/重置/normal"]["actual"] = [True, 0]
        out = contracts(self.s)
        self.assertEqual(out["changes"]["按钮/连续/改值"], "不可比")
        self.assertEqual(out["changes"]["快捷键/重置/normal"], "疑似回归")
        self.assertEqual(out["candidate"]["results"]["快捷键/重置/同值"]["status"], "对照失效")
        self.assertFalse(out["ready"])

    def test_partial_and_empty(self):
        a, b = self.pair()
        a.clear()
        b["按钮/连续/改值"]["actual"] = [2]
        b["按钮/连续/同值"]["actual"] = [9]
        out = contracts(self.s)
        self.assertFalse(out["ready"])
        self.assertEqual(out["candidate"]["results"]["按钮/连续/改值"]["status"], "待验证")
        self.assertEqual(out["candidate"]["results"]["按钮/连续/同值"]["status"], "失败")

    def test_bad_proof(self):
        self.pair()
        for key, value in (("plan", "旧计划"), ("version", "v1"), ("results", {"错号": {}})):
            altered = deepcopy(self.s)
            altered["candidate"][key] = value
            with self.assertRaises(ValueError):
                contracts(altered)
        self.s["entries"].pop()
        with self.assertRaises(ValueError):
            contracts(self.s)

    def test_invalid_cases(self):
        for patch in (dict(entries=[]),dict(entries=["a/a"]),dict(paths={}),
                      dict(entries=list(map(str,range(800)))),dict(paths={"空":[]}),dict(variants={})):
            with self.assertRaises(ValueError):
                contracts(dict(self.s, **patch))
        self.s["variants"]["改值"]["expect"] = self.s["variants"]["normal"]["expect"]
        with self.assertRaises(ValueError):
            contracts(self.s)

    def test_unsupported(self):
        for data in (dict(actual=[1, 1], evidence="通过"), dict(actual=[1, 1, 1], evidence="额外步骤")):
            with self.assertRaises(ValueError):
                observe(self.s, "新版本", lambda c: data)

    def test_example(self):
        spec = json.loads((SKILL/"references/contract-checks.md").read_text("utf8").split("```json")[1].split("```")[0])
        spec["baseline"] = observe(spec,"示例版本",run)
        self.assertTrue(contracts(spec)["ready"])
