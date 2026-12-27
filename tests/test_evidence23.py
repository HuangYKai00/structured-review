"""V2.2.1 历史证据、迟关联和风险一致性。使用真实临时台账。"""
import json
from argparse import Namespace
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from review import run
from receipt import Receipt
from snapshot import snapshot


def event(action, proof, **extra):
    return dict(id="F-001", action=action, evidence=proof, **extra)


class History(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="迟关联 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.req = json.loads((SKILL / "templates/round.json").read_bytes())
        for name in self.req["paths"]:
            (self.root / name).write_text("测试输入", encoding="utf8")
        self.req["token"] = snapshot(self.root, self.req["paths"])["token"]
        self.finding = self.req["findings"].pop()
        self.check = self.req["checks"][0]
        self.check.update(method="runtime", evidence="旧 FAIL", counterexample="错误分支 恒禁用")

    def write(self, phase="initial", *events, findings=()):
        self.req.update(phase=phase, events=list(events), findings=list(findings))
        with patch("sys.stdin", StringIO(json.dumps(self.req))):
            result = run(self.root, Namespace(action="record", case="late", inputs=["-"]))
        self.req["revision"] += 1
        return result

    def late(self):
        self.write()
        del self.check["counterexample"]
        self.check.update(observed="runtime", environment="合成运行版 2", evidence="复测仍失败")
        self.write("supplement", event("fixed", "修复提交"), findings=[self.finding])
        self.check.update(result="pass", environment="合成运行版 3", evidence="重新执行已出现重试按钮")

    def test_late_verification(self):
        self.late()
        with self.assertRaisesRegex(ValueError, "独立"):
            self.write("regression", event("verified", "   旧   fail"))
        self.assertFalse((self.root / "reviews/late/R000003.json").exists())
        self.assertEqual(self.write("regression", event("verified", "运行重试成功"))["verdict"], "通过")

    def test_late_counterexample(self):
        self.late()
        with self.assertRaisesRegex(ValueError, "独立"):
            self.write("regression", event("verified", "错误分支  恒禁用"))

    def test_reopen(self):
        self.late()
        self.write("regression", event("verified", "运行重试成功"))
        with self.assertRaisesRegex(ValueError, "新证据"):
            self.write("acceptance", event("reopen", "旧 fail", reason="疑似复发"))
        self.assertEqual(self.write("acceptance", event("reopen", "新版本再现", reason="复发"))["verdict"], "不通过")

    def test_current_failure_can_reopen_but_not_close(self):
        self.late()
        self.write("regression", event("verified", "运行重试成功"))
        self.check.update(result="fail", evidence="本轮再次恒禁用")
        again = event("reopen", self.check["evidence"], reason="新版本复发")
        with self.assertRaisesRegex(ValueError,"独立"):
            self.write("acceptance", again, event("fixed","再改"), event("verified",self.check["evidence"]))
        row = self.write("acceptance", again)
        self.assertEqual(row["counts"]["复发"],1)
        self.assertEqual(row["verdict"],"不通过")

    def test_unrelated(self):
        self.req["checks"].append(dict(self.check, id="AC2", evidence="其他域"))
        self.write(findings=[self.finding])
        self.assertEqual(self.write("supplement", event("fixed", "提交"), event("verified", "其他域"))
                         ["issues"][0]["state"], "closed")

    def test_old_proof_and_reason(self):
        self.check["rechecked"] = "旧说明"
        self.late()
        for old in ("旧 fail", "错误分支 恒禁用"):
            self.check.update(evidence=old)
            self.check.pop("rechecked", None)
            with self.assertRaisesRegex(ValueError, "rechecked"):
                self.write("regression")
            self.check["rechecked"] = "旧说明"
            with self.assertRaisesRegex(ValueError, "照抄"):
                self.write("regression")
        self.check["rechecked"] = "当前环境实测按钮已可重试"
        self.write("regression")

    def test_historical_event_is_not_a_new_pass(self):
        self.late()
        for proof in ("修复提交",self.finding["evidence"]):
            self.check.update(evidence=proof)
            with self.assertRaisesRegex(ValueError,"rechecked"):
                self.write("regression")

    def test_risk_does_not_assert_cause(self):
        facts = dict(grade="E1", impact="unknown", evidence="待查关联", required_failed=False)
        risk = dict(self.finding, level="R", grade="E1", blocking=False, severity_basis=facts)
        self.assertEqual(self.write(findings=[risk])["verdict"], "不通过")
        del self.check["counterexample"]
        self.check.update(result="pass", observed="runtime", evidence="已实测")
        self.assertEqual(self.write("supplement")["verdict"], "待验证")
        facts["required_failed"] = True
        with self.assertRaisesRegex(ValueError, "推测"):
            self.write("regression", findings=[risk])

    def test_sparse(self):
        row = self.write()
        del row["checks"]
        receipt = Receipt("late")
        receipt.append(row)
        out = receipt.view(True)
        for field in ("no_required_checks", "required_failures", "failed_checks", "pending_checks"):
            self.assertIsNone(out[field])
        self.assertEqual(out["original_verdict"], "不通过")

    def test_shared_validation(self):
        import retrospective
        self.write()
        self.req.update(phase="supplement")
        with patch("sys.stdin", StringIO(json.dumps(self.req))), patch(
            "retrospective._required", wraps=retrospective._required
        ) as required:
            out = run(self.root, Namespace(action="preview", case="late", inputs=["-"], receipt=True))
            self.assertEqual(out["verdict"], "不通过")
            self.assertEqual(required.call_count, 2)

    def test_history_gap_is_not_a_current_gap(self):
        first = self.write()
        del first["stats"]
        receipt = Receipt("late")
        receipt.append(first)
        receipt.append(self.write("supplement"))
        out = receipt.view(True)
        self.assertTrue(out["history_only"])
        self.assertIsNone(out["verdict"])
