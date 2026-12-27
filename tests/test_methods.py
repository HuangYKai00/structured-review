"""用固定证据验证审查方法和台账的交接。语义判断另见 methods 下的对照。"""
from copy import deepcopy
from itertools import permutations
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from ledger import advance
from snapshot import snapshot


class MethodTests(unittest.TestCase):
    def setUp(self):
        self.request = json.loads((SKILL / "templates/round.json").read_text("utf8"))
        self.snap = snapshot(ROOT / "tests/fixtures/v1.0.2", self.request["paths"])
        self.request["token"] = self.snap["token"]

    def test_role_order_preserves_conclusion_and_roots(self):
        # 同一问题的两份独立观察，加一个不同根因。比较语义和裁决，不要求新 ID 按同一顺序分配。
        a = self.request["findings"][0]
        b = dict(a, title="无法重新提交", evidence="错误页没有可用重试入口")
        c = dict(a, cause="reset-input", title="输入已清空", evidence="重试依赖的输入已丢失",
                 actual="失败时丢弃输入", fix="保留输入")
        for observations in permutations([a, b, c]):
            req = dict(self.request, findings=list(observations))
            out = advance({}, req, self.snap)
            self.assertEqual(out["verdict"], "不通过")
            self.assertEqual(out["counts"]["重复"], 1)
            self.assertEqual({i["cause"]: len(i["history"]) for i in out["issues"]},
                             {"missing-retry": 2, "reset-input": 1})

    def test_consensus_does_not_upgrade_inference(self):
        finding = dict(self.request["findings"][0], grade="E1")
        self.request["findings"] = [deepcopy(finding) for _ in range(3)]
        with self.assertRaisesRegex(ValueError, "E2/E3"):
            advance({}, self.request, self.snap)

    def test_missing_evidence_and_falsification(self):
        cold = dict(id="R7", required=True, method="foreground", observed="runtime",
                    result="pending", expected="冷启后读回", evidence="只有模拟存储单测")
        req = dict(self.request, phase="acceptance", findings=[], checks=[cold])
        self.assertEqual(advance({}, req, self.snap)["verdict"], "待验证")
        cold["result"] = "pass"
        with self.assertRaisesRegex(ValueError, "必需实测类型不匹配"):
            advance({}, req, self.snap)
        cold.update(result="fail", observed="foreground", evidence="合成反例，冷启读回为空")
        with self.assertRaisesRegex(ValueError, "pending"):
            advance({}, req, self.snap)
        cold["environment"] = "合成前台冷启动环境"
        self.assertEqual(advance({}, req, self.snap)["verdict"], "不通过")

    def test_frozen_history_counterexample(self):
        mixed = ROOT / "tests/fixtures/v1.0.1/reviews/mixed/R000002.json"
        prev = json.loads(mixed.read_text("utf8"))
        self.assertEqual([(i["id"], i["state"]) for i in prev["issues"]],
                         [("F-001", "verifying"), ("F-002", "open"), ("F-003", "rejected")])
        self.assertEqual(prev["verdict"], "不通过")
        cases = json.loads((SKILL / "evals/evals.json").read_text("utf8"))["evals"]
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        example = next(c for c in cases if c["id"] == 4)
        for item in prev["issues"]:
            self.assertIn(item["id"], example["prompt"])

    def test_routing_remains_selective(self):
        routes = json.loads((ROOT / "tools/context-v1.0.2.json").read_text("utf8"))["routes"]
        for label, route in routes.items():
            files = route["files"]
            self.assertEqual(len(set(files)), len(files))
            for path in files:
                self.assertTrue((SKILL / path).is_file())
            if "复审" in label:
                self.assertIn("references/incremental-review.md", files)
            if "深度" not in label and "题组" not in label:
                self.assertNotIn("references/review-protocol.md", files)
            if "写入" not in label:
                self.assertNotIn("references/record-schema.md", files)

    def test_method_locations(self):
        self.assertIn("历史不全用临时号", (SKILL / "SKILL.md").read_text("utf8"))
        self.assertIn("ID｜P/E｜阻塞是/否", (SKILL / "SKILL.md").read_text("utf8"))
        for name, terms in {
            "checklists/workflow": ("守卫", "不可达", "恢复", "残留"),
            "checklists/requirements": ("不变量", "正常样本", "取消"),
            "checklists/implementation": ("回执前", "重启", "权限", "读回"),
            "checklists/prototype": ("占位", "重试", "权限"),
            "checklists/planning": ("责任任务", "撤权", "回退"),
            "checklists/acceptance": ("逆查", "证伪", "待验证"),
            "checklists/regression": ("最短反例", "合法输入", "未测"),
            "references/incremental-review": ("共享契约", "传递", "隔离", "待定"),
            "references/evidence-policy": ("上游", "替代入口", "同权限", "不能据此升为 P1"),
            "references/review-protocol": ("顺序", "不共享初判", "多人推断不升级"),
        }.items():
            contents = (SKILL / (name + ".md")).read_text("utf8")
            for term in terms:
                self.assertIn(term, contents, name)
