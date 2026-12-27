"""T54 核对新请求，旧快照仍按当时的字段规则解释。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from ledger import advance
from project_rules import compare_rules
from report import render
from retrospective import missing_fields
from visuals import flow, html_report


class Rules211(unittest.TestCase):
    def setUp(self):
        self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))
        self.snap = dict(paths=self.req["paths"], files={"spec.md": "a"*64}, token=self.req["token"])
        self.failed = self.req["checks"][0]
        self.good = dict(self.failed, result="pass", evidence="Review W11", environment="A", rechecked="复核 A")
        self.issue = dict(self.req["findings"][0], level="P2", blocking=False)

    def first(self, checks, *issues, events=()):
        req = dict(self.req, checks=checks, findings=list(issues), events=list(events))
        return advance({}, req, self.snap)

    def next_round(self, prev, checks, *, restart=False, events=(), findings=()):
        req = dict(self.req, checks=checks, findings=list(findings), events=list(events),
                   revision=prev["revision"], phase="initial" if restart else "regression")
        if restart:
            req["restart_authorization"] = "测试授权重审"
        return advance(prev, req, self.snap)

    def test_new_and_reclassified_defect_must_block_even_without_basis(self):
        for level in ("P2", "P3"):
            bad = dict(self.issue, level=level)
            with self.subTest(level=level), self.assertRaisesRegex(ValueError, "必要项.*阻塞"):
                self.first([self.failed], bad)
            event = dict(id="F-001", action="reclassify", evidence="补充范围", reason="有替代路径", finding=bad)
            with self.assertRaisesRegex(ValueError, "必要项.*阻塞"):
                self.first([self.failed], self.req["findings"][0], events=[event])
            out = self.first([self.failed], dict(bad, blocking=True))
            self.assertEqual((out["issues"][0]["level"], out["verdict"]), (level, "不通过"))

    def test_current_failed_check_blocks_decision_and_repeat_observation(self):
        first = self.first([self.good], self.issue)
        original = deepcopy(first)
        for action in ("defer", "accept"):
            event = dict(id="F-001", action=action, evidence="本轮决定", decision="延期")
            with self.assertRaisesRegex(ValueError, "必要项.*阻塞"):
                self.next_round(first, [self.failed], events=[event])
            out = self.next_round(first, [self.good], events=[event])
            self.assertEqual(out["verdict"], "有条件通过")
        with self.assertRaisesRegex(ValueError, "必要项.*阻塞"):
            self.next_round(first, [self.failed], findings=[self.issue])
        self.assertEqual(original, first)

    def test_only_linked_required_failures_block(self):
        optional = dict(self.failed, id="B", required=False)
        decision = dict(id="F-001", action="accept", evidence="已知", decision="用户确认")
        out = self.first([self.failed, optional], dict(self.issue, check_ids=["B"]), events=[decision])
        self.assertEqual(out["issues"][0]["state"], "accepted")
        self.assertEqual(out["verdict"], "不通过")

    def test_reused_evidence_looks_up_all_previous_ids(self):
        prior = self.first([self.good, dict(self.good, id="AC2", rechecked="核验 ZweI")])
        c = dict(self.good, id="新编号", evidence=" REVIEW\tW11 ", environment="B")
        for reason in ("复核   a", "核验\n ZWEI"):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "照抄"):
                self.next_round(prior, [dict(c, rechecked=reason)], restart=True)
        out = self.next_round(prior, [dict(c, rechecked="已在 B 复核新编号")], restart=True)
        self.assertEqual(out["verdict"], "通过")

    def test_same_id_with_other_old_proof_still_requires_fresh_explanation(self):
        other = dict(self.good, id="AC2", evidence="其他材料", rechecked="其他说明")
        first = self.first([self.good, other])
        with self.assertRaisesRegex(ValueError, "照抄"):
            self.next_round(first, [dict(self.good, evidence=other["evidence"]), other])
        self.assertEqual(self.next_round(first, [self.good, other])["verdict"], "通过")

    def test_mismatch_needs_pending_or_explicit_static_counterexample(self):
        bad = dict(self.failed, method="foreground")
        for reason in (None, "", " ", 1, False):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "pending"):
                self.first([dict(bad, counterexample=reason)])
        pending = self.first([dict(bad, result="pending", evidence="未在指定前台验收")])
        self.assertEqual(pending["verdict"], "待验证")
        good = dict(bad, counterexample="唯一控制分支恒禁用重试，任何前台均无法触发")
        result = self.first([good])
        self.assertEqual(result["verdict"], "不通过")
        self.assertIn(good["counterexample"], render(result))
        self.assertIn(good["counterexample"], flow(None, [result]))
        page = html_report([result])
        self.assertIn(good["counterexample"], page)
        self.assertIn("if(c.counterexample)", page)
        self.assertEqual(missing_fields(result), [])
        for changed in [dict(result="pass"), dict(result="pending"), dict(observed="runtime")]:
            with self.assertRaises(ValueError):
                self.first([dict(good, **changed)])
        del good["observed"]
        with self.assertRaisesRegex(ValueError, "pending"):
            self.first([good])

    def test_explicit_project_rule_still_takes_priority(self):
        check = dict(self.failed, method="foreground", counterexample="提交分支恒禁用")
        rules = dict(required_checks=[dict(id="AC1", method="foreground", expected=check["expected"])])
        conflicts = compare_rules(rules, dict(self.req, checks=[check]))["conflicts"]
        self.assertTrue(any("pending" in text for text in conflicts))

    def test_risk_basis_allows_omitted_blocking_and_preference_is_not_risk(self):
        risk = dict(self.issue, level="R", grade="E1")
        for grade in ("E0", "E2", "E3"):
            with self.assertRaisesRegex(ValueError, "风险 R"):
                self.first([self.good], dict(risk, grade=grade))
        risk["severity_basis"] = dict(grade="E1", impact="unknown", required_failed=False, evidence="缺入口")
        explicit = self.first([self.good], risk)
        self.assertEqual(explicit["verdict"], "待验证")
        del risk["blocking"]
        implicit = self.first([self.good], risk)
        self.assertEqual(implicit["verdict"], explicit["verdict"])
        self.assertNotIn("blocking", implicit["issues"][0])
        blocked = self.first([self.good], dict(risk, blocking=True, check_ids=[]))
        self.assertTrue(blocked["issues"][0]["blocking"])
        self.assertEqual(blocked["verdict"], "待验证")
        with self.assertRaisesRegex(ValueError, "不一致"):
            self.first([self.good], dict(self.issue, severity_basis=risk["severity_basis"]))

    def test_archive_keeps_previous_method_contract(self):
        old = self.first([self.failed])
        old["checks"][0]["method"] = "foreground"
        self.assertEqual(missing_fields(old, critical=True), [])
        self.assertEqual(old["verdict"], "不通过")
        with self.assertRaisesRegex(ValueError, "pending"):
            self.first(old["checks"])
        self.assertEqual(self.next_round(old, [dict(old["checks"][0], result="pending")])["verdict"], "待验证")
