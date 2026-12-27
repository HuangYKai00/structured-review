"""V2.1.1 关单只采纳本次独立复验。命令行用例限定在临时项目。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from ledger import advance
from snapshot import snapshot


def event(action, evidence, **fields):
    return dict(id="F-001", action=action, evidence=evidence, **fields)


class IndependentClosure(unittest.TestCase):
    def setUp(self):
        self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))
        self.snap = dict(paths=self.req["paths"], files={"spec.md": "a"*64}, token=self.req["token"])
        self.check = self.req["checks"][0]
        self.good = dict(self.check, result="pass", evidence="本次点击重试后原页恢复")
        self.finding = self.req["findings"][0]
        self.fixed = event("fixed", "补丁增加重试")

    def regression(self, prior, proof, *, events=None, checks=None, findings=None):
        events = [self.fixed] if events is None else events
        req = dict(self.req, phase="regression", revision=prior["revision"], findings=findings or [],
                   checks=checks or [self.good], events=[*events, event("verified", proof)])
        return advance(prior, req, self.snap)

    def test_observation_and_reclassification_are_not_retests(self):
        self.finding["evidence"] = "初始 Failed"
        proof = dict(origin="provided", environment="W11", steps="提交错误文件", result="回放 BLOCKED")
        basis = dict(grade="E3", impact="core", alternative="none", required_failed=True, evidence="核心 ONLY")
        changed = dict(self.finding, grade="E3", evidence="改判 New", severity_basis=basis, reproduction=proof)
        decision = event("reclassify", "重新定级 VerifiedFacts", reason="已有运行记录", finding=changed)
        prior = advance({}, dict(self.req, events=[decision]), self.snap)
        original = deepcopy(prior)
        for old in (self.finding["evidence"], decision["evidence"], changed["evidence"],
                    basis["evidence"], proof["result"], self.check["evidence"]):
            copied = "  " + old.upper().replace(" ", "\t\n　") + "  "
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, "独立验证"):
                self.regression(prior, copied)
        self.assertEqual(prior, original)
        valid = self.regression(prior, self.good["evidence"])
        self.assertEqual((valid["issues"][0]["state"], valid["verdict"]), ("closed", "通过"))

    def test_verification_after_supplement_and_in_batch(self):
        prior = advance({}, dict(self.req, events=[self.fixed]), self.snap)
        more = dict(self.finding, evidence="补充定位到失败分支")
        with self.assertRaisesRegex(ValueError, "独立验证"):
            self.regression(prior, more["evidence"], events=[], findings=[more])
        for proof in (more["evidence"], self.check["evidence"]):
            req = dict(self.req, findings=[more], events=[self.fixed, event("verified", proof)])
            with self.subTest(proof=proof), self.assertRaisesRegex(ValueError, "独立验证"):
                advance({}, req, self.snap)

    def test_unrelated_checks_do_not_block_valid_retest(self):
        other = dict(self.check, id="AC2", required=False, evidence="原页重试成功", expected="禁用重试")
        first = dict(self.req, checks=[self.check, other])
        prior = advance({}, first, self.snap)
        valid = self.regression(prior, other["evidence"], checks=[self.good, other])
        self.assertEqual(valid["issues"][0]["state"], "closed")

    def test_reclassification_does_not_erase_prior_failed_check(self):
        new = dict(self.finding, check_ids=[], evidence="新定位")
        old = event("reclassify", "修订关联", reason="重新定位原因", finding=new)
        initial = advance({}, dict(self.req, events=[old]), self.snap)
        with self.assertRaisesRegex(ValueError, "独立验证"):
            self.regression(initial, self.check["evidence"])

    def test_same_failure_counts_twice_but_cannot_close(self):
        failed = event("failed", "失败页仍无入口")
        events = [self.fixed, failed, event("fixed", "再次加入口")]
        prior = advance({}, self.req, self.snap)
        with self.assertRaisesRegex(ValueError, "独立验证"):
            self.regression(prior, failed["evidence"], events=events)
        result = advance({}, dict(self.req, events=events+[failed]), self.snap)
        self.assertEqual(result["issues"][0]["failures"], 2)
        self.assertEqual(result["stop"], ["F-001 两次修复失败"])

    def test_cli_refuses_failure_from_two_rounds_ago_without_writing(self):
        def cli(action, req, code):
            result = subprocess.run([sys.executable, "-B", "-X", "utf8", SKILL/"scripts/review.py",
                                     action, "case", "-"], cwd=root, encoding="utf8", capture_output=True,
                                    input=json.dumps(req), timeout=15)
            self.assertEqual(result.returncode, code, result.stderr)
            if code:
                self.assertIn("独立验证", result.stderr)
                self.assertEqual(result.stdout, "")
            else:
                return json.loads(result.stdout)

        def files():
            return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in self.req["paths"]:
                (root / name).write_text("测试材料", "utf8")
            self.req["token"] = snapshot(root, self.req["paths"])["token"]
            cli("record", self.req, 0)
            waiting = dict(self.check, result="pending", evidence="等待回放")
            second = dict(self.req, phase="supplement", revision=1, findings=[], checks=[waiting], events=[self.fixed])
            cli("record", second, 0)
            before = files()
            third = dict(second, phase="regression", revision=2, checks=[self.good],
                         events=[event("verified", self.check["evidence"])])
            for action in ("preview", "record"):
                cli(action, third, 2)
                self.assertEqual(files(), before)
            third["events"] = [event("verified", self.good["evidence"])]
            self.assertEqual(cli("record", third, 0)["verdict"], "通过")
            self.assertTrue(all(p.read_bytes() == content for p, content in before.items()))
