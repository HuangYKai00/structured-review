"""V2.0.1 复盘降级。只改内存副本，核对原裁决、历史身份和统计缺口。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from insights import patterns
from ledger import advance
from retrospective import history_conflicts, missing_fields, retrospective


def archive():
    folder = ROOT / "tests/fixtures/v1.0.3/reviews/archive"
    first, second = [json.loads(p.read_text("utf8")) for p in sorted(folder.glob("R*.json"))]
    reopen = dict(id="F-001", action="reopen", reason="换版", evidence="新分支又缺失重试按钮")
    request = dict(second["request"], phase="acceptance", revision=2, findings=[], events=[reopen])
    return [first, second, advance(second, request, second["snapshot"])]


class History201(unittest.TestCase):
    def assert_incomplete(self, history):
        original = deepcopy(history)
        view = patterns(history)
        self.assertTrue(view["gaps"])
        self.assertIsNone(view["recurrences"])
        self.assertEqual(view["suggestions"], [])
        recap = retrospective(history)
        self.assertIsNone(recap["recurrences"])
        self.assertTrue(any(row["missing"] for row in recap["rounds"]))
        self.assertEqual([r["verdict"] for r in recap["rounds"]], [r["verdict"] for r in history])
        self.assertEqual(original, history)

    def test_missing_verification_before_reopening(self):
        for field in ("action", "id", "evidence", "round"):
            with self.subTest(field=field):
                history = archive()
                for row in history[1:]:
                    row["issues"][0]["history"][2].pop(field)
                    self.assertTrue(missing_fields(row, critical=True))
                self.assert_incomplete(history)
        history = archive()
        history[-1]["issues"][0]["history"].pop(2)
        self.assertTrue(missing_fields(history[-1], critical=True))
        self.assert_incomplete(history)

    def test_invalid_events_cannot_support_counts(self):
        for event in (None, [], {}, {"round": 1, "observation": None},
                      {"round": 1, "observation": ["非对象"]}):
            with self.subTest(event=event):
                row = archive()[0]
                row["issues"][0]["history"][0] = event
                self.assertTrue(missing_fields(row, critical=True))
                self.assert_incomplete([row])
        for change in (dict(action=None), dict(action=[]), dict(action="unknown"),
                       dict(id="F-002"), dict(round=True), dict(attempt=2),
                       dict(observation=None), dict(evidence="  ")):
            with self.subTest(change=change):
                history = archive()[:2]
                history[-1]["issues"][0]["history"][-1].update(change)
                self.assertTrue(missing_fields(history[-1], critical=True))
                self.assert_incomplete(history)

    def test_invalid_containers_and_issue_fields(self):
        for field, value in (("issues", 3), ("issues", [None]), ("issues", ["x"]),
                             ("checks", [None]), ("snapshot", []), ("stop", [{}]), ("links", [5])):
            with self.subTest(field=field, value=value):
                row = dict(archive()[0], **{field: value})
                self.assertTrue(missing_fields(row, critical=True))
                self.assertTrue(retrospective([row])["rounds"][0]["missing"])
                if field == "issues":
                    self.assert_incomplete([row])
        for field, value in (("history", 1), ("history", {}), ("id", []), ("first", True),
                             ("state", None), ("level", []), ("fingerprint", "另一根因"),
                             ("check_ids", [{}]), ("source", {})):
            with self.subTest(field=field):
                row = archive()[0]
                row["issues"][0][field] = value
                self.assertTrue(missing_fields(row, critical=True))
                self.assert_incomplete([row])

    def test_conflicting_or_missing_prior_issue(self):
        first, second, _ = archive()
        second["issues"][0]["history"][0]["observation"]["title"] = "改写首轮事件"
        self.assertTrue(history_conflicts(first, second))
        self.assert_incomplete([first, second])
        second["issues"].clear()
        self.assertTrue(history_conflicts(first, second))
        self.assert_incomplete([first, second])

    def test_incomplete_metrics_do_not_block_or_erase_evidence(self):
        for counts in (None, False, [], {}, {"复发": 0}, {"复发": "1"}, {"复发": True}):
            with self.subTest(counts=counts):
                history = archive()
                last = history[-1]
                last.update(counts=counts, stats=None, request=None)
                self.assertEqual(missing_fields(last, critical=True), [])
                self.assertIsNone(retrospective(history)["recurrences"])
                self.assertEqual(patterns(history)["recurrences"], 1)

    def test_valid_neighbor_and_event_references_survive(self):
        history = archive()
        history[-1]["issues"].insert(0, None)
        view = patterns(history)
        self.assertTrue(view["gaps"])
        self.assertIsNone(view["recurrences"])
        ref, = view["suggestions"][0]["events"]
        self.assertEqual((ref["id"], ref["round"], ref["event"]), ("F-001", 3, 4))
        self.assertEqual((ref["verified"]["round"], ref["verified"]["event"]), (2, 3))

    def test_reopening_a_rejection_is_a_known_zero(self):
        row = archive()[0]
        req = dict(row["request"], events=[
            dict(id="F-001", action="reject", decision="不适用", evidence="旧适用范围"),
            dict(id="F-001", action="reopen", reason="新决定", evidence="补充依据"),
        ])
        history = [advance({}, req, row["snapshot"])]
        self.assertEqual(patterns(history)["gaps"], [])
        self.assertEqual(patterns(history)["recurrences"], 0)
        self.assertEqual(retrospective(history)["recurrences"], 0)

    def test_incomplete_repeat_count_is_not_a_certain_zero(self):
        row = archive()[0]
        req = dict(row["request"], findings=row["request"]["findings"] * 2)
        recorded = advance({}, req, row["snapshot"])
        self.assertEqual(retrospective([recorded])["repeated_observations"], 1)
        recorded["counts"].pop("重复")
        self.assertEqual(missing_fields(recorded, critical=True), [])
        view = retrospective([recorded])
        self.assertIn("counts.重复", view["rounds"][0]["missing"])
        self.assertIsNone(view["repeated_observations"])
        self.assertEqual(view["recurrences"], 0)

    def test_valid_sparse_counters_and_legacy_attempts(self):
        history = archive()
        for row in history[1:]:
            for event in row["issues"][0]["history"]:
                event.pop("attempt", None)
        self.assertFalse(any(missing_fields(row) for row in history))
        self.assertEqual(patterns(history)["gaps"], [])
        self.assertEqual(retrospective(history)["recurrences"], 1)
        self.assertEqual(retrospective(history)["repeated_observations"], 0)


if __name__ == "__main__":
    unittest.main()
