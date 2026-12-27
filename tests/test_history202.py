"""T37、T38 逐项核对历史缺口、证据出处及同轮事件顺序。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from insights import patterns
from ledger import advance
from retrospective import audit_round, missing_fields, retrospective


class History202(unittest.TestCase):
    def setUp(self):
        path = ROOT / "tests/fixtures/v1.0.3/reviews/archive/R000001.json"
        self.row = json.loads(path.read_text("utf8"))
        self.req = self.row["request"]
        self.miss = dict(self.req["findings"][0], source="漏检")

    def first(self, *findings, events=()):
        req = dict(self.req, findings=list(findings), events=list(events))
        return advance({}, req, self.row["snapshot"])

    def test_separate_readability_append_and_counts(self):
        row = self.first(self.miss, self.miss)
        del row["stats"], row["counts"]["重复"]
        audit = audit_round(row)
        self.assertEqual(audit.append_gaps, [])
        self.assertEqual(audit.stat_gaps, ["stats", "counts.重复"])
        self.assertEqual(audit.counts, {"复发": 0})
        self.assertEqual(audit.readable, row["issues"])
        del row["stop"]
        self.assertEqual(missing_fields(row, critical=True), ["stop"])
        self.assertEqual(audit_round(row).readable, row["issues"])
        self.assertEqual(patterns([row])["missed"], 1)
        self.assertIsNone(retrospective([row])["repeated_observations"])

    def test_bad_neighbor_never_renumbers_valid_events(self):
        row = self.first(self.miss, dict(self.miss, cause="missing-input"))
        row["issues"].insert(0, None)
        audit = audit_round(row)
        self.assertEqual(audit.append_gaps, ["issues[0].issue"])
        self.assertEqual(audit.counts, {})
        self.assertEqual(audit.readable, row["issues"][1:])
        self.assertEqual(retrospective([row])["first_defect_sources"], {"漏检": 2})
        view = patterns([row])
        self.assertIsNone(view["recurrences"])
        refs = view["suggestions"][0]["events"]
        self.assertEqual([(e["id"], e["event"]) for e in refs], [("F-001", 1), ("F-002", 1)])

    def test_ambiguous_fingerprint_or_id_disqualifies_only_affected_evidence(self):
        for key in ("F-001", "F-003"):
            with self.subTest(key=key):
                row = self.first(self.miss, dict(self.miss, cause="unrelated"))
                row["issues"].append(dict(row["issues"][0], id=key))
                self.assertIn("issues[2].id/fingerprint", missing_fields(row, critical=True))
                view = patterns([row])
                self.assertFalse(view["complete"])
                self.assertEqual(view["missed"], 1)
                ref, = view["suggestions"][0]["events"]
                self.assertEqual(ref["id"], "F-002")

    def test_multiple_reopenings_keep_original_evidence_positions(self):
        initial = dict(self.miss, source="待定")
        events = [dict(id="F-001", action="reclassify", evidence="确认漏检",
                       reason="原范围已包含", finding=self.miss)]
        for n in (1, 2):
            events.extend([dict(id="F-001", action="fixed", evidence=f"修复 {n}"),
                           dict(id="F-001", action="verified", evidence=f"复核 {n}"),
                           dict(id="F-001", action="reopen", reason="换版", evidence=f"再次失败 {n}")])
        row = self.first(initial, dict(initial, evidence="同轮补证"), events=events)
        original = deepcopy(row)
        view = patterns([row])
        self.assertEqual((view["missed"], view["recurrences"], view["gaps"]), (1, 2, []))
        by_kind = {p["kind"]: p["events"] for p in view["suggestions"]}
        miss, = by_kind["漏检"]
        self.assertEqual((miss["event"], miss["evidence"], miss["finding_evidence"]),
                         (3, "确认漏检", self.miss["evidence"]))
        self.assertEqual([(r["event"], r["verified"]["event"]) for r in by_kind["复发"]], [(6, 5), (9, 8)])
        self.assertEqual(audit_round(row).counts, {"复发": 2, "重复": 1})
        self.assertEqual(row, original)


if __name__ == "__main__":
    unittest.main()
