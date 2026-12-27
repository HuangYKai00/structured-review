"""验证本功能的可追溯建议和共享组件的传播方向，全部使用内存副本。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from insights import impact, impact_scope, patterns
from ledger import advance


def fixture(version, case):
    path = ROOT / "tests/fixtures" / version / "reviews" / case
    return [json.loads(p.read_text("utf8")) for p in sorted(path.glob("R*.json"))]


class HistoryTests(unittest.TestCase):
    def setUp(self):
        first = fixture("v1.0.3", "archive")[0]
        self.request = first["request"]
        self.snap = first["snapshot"]
        self.base = advance({}, dict(self.request, findings=[]), self.snap)
        self.miss = dict(self.request["findings"][0], source="漏检")

    def regression(self, *findings, events=()):
        req = dict(self.request, phase="regression", revision=1, findings=list(findings), events=list(events))
        return advance(self.base, req, self.snap)

    def test_repeat_is_one_issue_with_original_evidence(self):
        extra = dict(self.miss, evidence="补充定位，同因")
        other = dict(self.miss, cause="missing-input", evidence="未保留输入")
        second = self.regression(self.miss, extra, other)
        third = advance(second, dict(self.request, phase="acceptance", revision=2, findings=[]), self.snap)
        history = [self.base, second, third]
        original = deepcopy(history)
        view = patterns(history)
        self.assertEqual(history, original)
        self.assertEqual(view["missed"], 2)
        self.assertEqual(view["recurrences"], 0)
        self.assertEqual(len(view["suggestions"]), 1)
        group = view["suggestions"][0]
        self.assertEqual((group["kind"], group["count"]), ("漏检", 2))
        self.assertEqual([ref["id"] for ref in group["events"]], ["F-001", "F-002"])
        self.assertEqual([ref["evidence"] for ref in group["events"]], [self.miss["evidence"], other["evidence"]])
        for ref in group["events"]:
            self.assertEqual(ref["round"], 2)
            self.assertEqual(ref["event"], 1)

    def test_no_rejected_or_reclassified_false_positive(self):
        reject = dict(id="F-001", action="reject", decision="已有保护", evidence="上游拦截")
        converted = dict(id="F-002", action="reclassify", reason="未实测", evidence="缺少材料",
                         finding=dict(self.miss, level="R", grade="E1", cause="uncertain"))
        second = self.regression(self.miss, dict(self.miss, cause="uncertain"), events=[reject, converted])
        self.assertEqual(patterns([self.base, second])["suggestions"], [])

    def test_reclassification_requires_decision_and_direct_finding_evidence(self):
        initial = dict(self.miss, source="待定", grade="E1", level="R")
        decision = dict(id="F-001", action="reclassify", reason="复核确认",
                        evidence="周会决定重新分类", finding=dict(self.miss, evidence="第12行没有按钮"))
        second = self.regression(initial, events=[decision])
        view = patterns([self.base, second])
        self.assertEqual((view["missed"], view["gaps"]), (1, []))
        citation = view["suggestions"][0]["events"][0]
        self.assertEqual((citation["action"], citation["round"], citation["event"]), ("reclassify", 2, 2))
        self.assertEqual(citation["evidence"], decision["evidence"])
        self.assertEqual(citation["finding_evidence"], decision["finding"]["evidence"])
        for field in ("evidence", "finding", "finding.evidence", "finding.level", "finding.grade"):
            with self.subTest(field=field):
                row = deepcopy(second)
                event = row["issues"][0]["history"][1]
                if "." in field:
                    event["finding"].pop(field.split(".")[1])
                else:
                    event.pop(field)
                view = patterns([self.base, row])
                self.assertTrue(view["gaps"])
                self.assertEqual((view["missed"], view["suggestions"]), (0, []))

    def test_missing_latest_classification_is_an_explicit_gap(self):
        for field in ("level", "state", "source", "evidence", "first", "grade", "node"):
            with self.subTest(field=field):
                row = self.regression(self.miss)
                row["issues"][0].pop(field)
                view = patterns([self.base, row])
                self.assertIn(field, str(view["gaps"]))
                self.assertEqual((view["missed"], view["suggestions"]), (0, []))

    def test_only_reopening_verified_closed_is_recurrence(self):
        first, second = fixture("v1.0.3", "archive")
        reopen = dict(id="F-001", action="reopen", reason="新的独立证据", evidence="再次无法重试")
        req = dict(second["request"], phase="acceptance", revision=2, findings=[], events=[reopen])
        third = advance(second, req, second["snapshot"])
        view = patterns([first, second, third])
        self.assertEqual((view["missed"], view["recurrences"]), (0, 1))
        citation = view["suggestions"][0]["events"][0]
        self.assertEqual((citation["round"], citation["evidence"]), (3, reopen["evidence"]))
        self.assertEqual(citation["verified"]["round"], 2)
        self.assertEqual(citation["verified"]["evidence"], second["request"]["events"][1]["evidence"])

    def test_reopened_rejection_and_missing_recurrence_proof(self):
        events = [dict(id="F-001", action="reject", decision="范围有误", evidence="旧版要求"),
                  dict(id="F-001", action="reopen", reason="新决定", evidence="重新确认")]
        second = self.regression(self.miss, dict(self.miss, source="复发", cause="unverified"), events=events)
        view = patterns([self.base, second])
        self.assertEqual(view["suggestions"], [])
        self.assertTrue(view["gaps"])

    def test_missing_event_or_evidence_is_not_a_pattern(self):
        for field in ("history", "evidence"):
            row = self.regression(self.miss)
            issue = row["issues"][0]
            if field == "history":
                issue.pop("history")
            else:
                issue["history"][0]["observation"].pop("evidence")
            view = patterns([self.base, row])
            self.assertTrue(view["gaps"])
            self.assertEqual(view["suggestions"], [])

    def test_history_source_is_not_global(self):
        second = self.regression(self.miss)
        self.assertEqual(patterns([self.base, second])["missed"], 1)
        self.assertEqual(patterns(fixture("v1.0", "legacy"))["suggestions"], [])
        self.assertEqual(patterns(fixture("v1.0.1", "mixed"))["suggestions"], [])
        with self.assertRaises(ValueError):
            patterns([self.base, second, self.base])
        with self.assertRaises(ValueError):
            patterns([])


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.model = dict(
            modules={"校验": ["字典"], "字典": [], "上传": ["校验", "重试"], "重试": ["上传"],
                     "恢复": ["校验"], "界面": ["上传", "恢复"], "外设": None, "打印": ["外设"], "退出": []},
            edges=[
                dict(id="e1", modules=["界面"], requirements=["R1"], evidence="入口连线"),
                dict(id="e2", modules=["上传"], requirements=["R2"], evidence=""),
                dict(id="e3", modules=["恢复", "重试"], requirements=[], evidence="重试逻辑"),
                dict(id="e4", modules=["打印"], requirements=["R3"], evidence="打印页"),
                dict(id="e5", modules=[], requirements=[], evidence=""),
                dict(id="e6", modules=["退出"], requirements=["R4"], evidence="退出页"),
            ])
        self.generated = dict(paths=[
            dict(id="V001", edges=["e1", "e2", "e6"], assumptions={"online": True}, end="退出页", terminal=True),
            dict(id="V002", edges=["e4"], end="打印页", terminal=False),
            dict(id="V003", edges=["e6"], end="退出页", terminal=True),
        ], uncovered=[dict(id="e3", reason="步数上限"), dict(id="e5", reason="缺入口")])

    def test_only_known_callers_and_affected_paths(self):
        saved = deepcopy((self.model, self.generated))
        view = impact(self.model, self.generated, ["校验", "校验"])
        self.assertEqual((self.model, self.generated), saved)
        self.assertEqual(view["changed"], ["校验"])
        self.assertEqual(set(view["affected_modules"]), {"校验", "上传", "重试", "恢复", "界面"})
        self.assertEqual(view["chains"]["重试"], ["校验", "上传", "重试"])
        self.assertEqual(view["affected_edges"], ["e1", "e2", "e3"])
        self.assertEqual(len(view["affected_paths"]), 1)
        path = view["affected_paths"][0]
        self.assertEqual((path["id"], path["hits"]), ("V001", ["e1", "e2"]))
        self.assertEqual(path["assumptions"], {"online": True})
        self.assertEqual((path["end"], path["terminal"]), ("退出页", True))
        self.assertNotIn("终点", str(view["gaps"]))
        self.assertEqual(view["uncovered"], [dict(id="e3", reason="步数上限")])
        for text in ("e2 缺少边证据", "e3 缺少需求映射", "e5 未映射模块", "外设"):
            self.assertIn(text, str(view["gaps"]))

    def test_order_and_cycle_stable(self):
        view = impact(self.model, self.generated, ["恢复", "上传"])
        self.model["modules"]["界面"].reverse()
        self.assertEqual(view, impact(self.model, self.generated, ["上传", "恢复"]))
        self.assertEqual(set(view["affected_modules"]), {"上传", "恢复", "重试", "界面"})

    def test_precomputed_scope_preserves_nonterminal_path_gap_without_mutation(self):
        scope = impact_scope(self.model, ["打印"])
        self.assertEqual(scope["affected_edges"], ["e4"])
        saved = deepcopy(scope)
        view = impact(self.model, self.generated, ["打印"], scope=scope)
        self.assertEqual(scope, saved)
        self.assertEqual(view, impact(self.model, self.generated, ["打印"]))
        self.assertEqual(view["uncovered"], [])
        path, = view["affected_paths"]
        self.assertEqual((path["end"], path["terminal"]), ("打印页", False))
        self.assertIn("V002 止于 打印页，未到达终点", view["gaps"])
        with self.assertRaises(ValueError):
            impact(self.model, self.generated, ["退出"], scope=scope)

    def test_missing_terminal_information_is_not_terminal_success(self):
        self.generated["paths"][0].pop("terminal")
        view = impact(self.model, self.generated, ["上传"])
        self.assertIsNone(view["affected_paths"][0]["terminal"])
        self.assertIn("V001 缺少终点信息", view["gaps"])

    def test_unmapped_change_with_unknown_dependencies(self):
        self.model["modules"]["后台同步"] = None
        view = impact(self.model, self.generated, ["后台同步"])
        self.assertEqual(view["affected_modules"], ["后台同步"])
        self.assertEqual(view["affected_paths"], [])
        self.assertIn("模块 后台同步 的依赖未知", view["gaps"])
        self.assertIn("受影响模块 后台同步 未直接关联模型边", view["gaps"])

    def test_unknown_change_is_gap_not_all_modules(self):
        view = impact(self.model, self.generated, ["未知"])
        self.assertIn("未知", str(view["gaps"]))
        self.assertEqual(view["affected_modules"], [])
        self.assertEqual(view["affected_paths"], [])
        self.assertEqual(view["uncovered"], [])
        for changes in (None, [], [1], [" "], "上传"):
            with self.assertRaises(ValueError):
                impact(self.model, self.generated, changes)


if __name__ == "__main__":
    unittest.main()
