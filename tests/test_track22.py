"""只用开发记录和内存中的计数样例，绝不读取用户项目台账。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import track_v22 as track


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(track.DEFAULT.read_bytes())

    def test_observation_is_not_a_blind_trial(self):
        change, architecture = self.data["development"]
        self.assertIsNone(architecture["before"]["cli_exit"])
        self.assertIsNone(architecture["after"]["cli_exit"])
        self.assertEqual([architecture[k]["test_exit"] for k in ("before","after")],[1,0])
        self.assertEqual(change["before"]["cli_exit"], 2)
        self.assertEqual(change["after"]["cli_exit"], 0)
        self.assertEqual(change["evidence"],
                         "test_receipt22.ReceiptTests.test_sparse_identity_and_missing_checks")
        self.assertEqual(change["before"]["test_exit"], 1)
        self.assertEqual(change["after"]["test_exit"], 0)
        result = track.summarize(self.data)
        self.assertEqual(result["development"], 2)
        self.assertEqual(result["blind"], 0)
        self.assertIn("modeled", result)
        self.assertIsNone(result["modeled"]["miss_rate"])
        self.assertIsNone(result["modeled"]["false_positive_rate"])
        self.assertIsNone(result["gain"])

    def trial(self, number, truth, guide, modeled):
        return dict(id=f"case-{number}", truth=truth, guide=guide, modeled=modeled,
                    independent=truth is not None,
                    truth_ref=f"review-{number}" if truth is not None else None,
                    guide_ref=f"guide-{number}", modeled_ref=f"model-{number}")

    def test_independent_labels_only(self):
        self.data["blind"] = [self.trial(1, True, False, True),
                              self.trial(2, True, True, False),
                              self.trial(3, True, False, True),
                              self.trial(4, False, True, False),
                              self.trial(5, None, False, True)]
        result = track.summarize(self.data)
        self.assertEqual(result["verified"], 4)
        self.assertEqual(result["guide"]["false_positive_rate"], 1)
        self.assertEqual(result["guide"]["false_share"], 1 / 2)
        self.assertEqual(result["modeled"]["miss_rate"], 1 / 3)
        self.assertEqual(result["gain"], dict(added=2, lost=1, positives=3, recall_delta=1 / 3))
        for missing in (dict(independent=False), dict(truth_ref=None),
                        dict(truth_ref="guide-1"), dict(modeled_ref="guide-1")):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                track.summarize(dict(self.data, blind=[dict(self.data["blind"][0], **missing)]))

    def test_reject_mixed_or_untraceable_data(self):
        change = self.data["development"][0]
        unknown = self.trial(1, None, False, True)
        for patch in (dict(version="2.1.3"), dict(scope="other"), dict(source="codex"),
                      dict(blind={}), dict(development=[change, change]),
                      dict(development=[dict(change, evidence="")]),
                      dict(development=[dict(change, before={"test_exit": 1})]),
                      dict(development=[dict(change, after=dict(change["after"], cli_exit=None))]),
                      dict(development=[dict(change, after=dict(change["after"], cli_exit=False))]),
                      dict(blind=[dict(unknown, id=change["id"])]),
                      dict(blind=[unknown, dict(unknown, id="other")]),
                      dict(blind=[dict(unknown, guide_ref="../secret")]),
                      dict(blind=[dict(unknown, modeled=1)]),
                      dict(blind=[dict(unknown, prompt="原始项目内容")])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                track.summarize(dict(self.data, **patch))

    def test_negative_only_has_no_recall_denominator(self):
        result = track.summarize(dict(self.data, blind=[self.trial(1, False, True, False)]))
        self.assertEqual(result["verified"], 1)
        self.assertIsNone(result["gain"])
        self.assertIsNone(result["modeled"]["miss_rate"])
        self.assertIsNone(result["modeled"]["false_share"])
        self.assertEqual(result["modeled"]["false_positive_rate"], 0)

    def test_cli_scoped_data_and_duplicate_keys(self):
        data = dict(self.data, scope="project-01", source="agents", version="2.2.1",
                    development=[], blind=[self.trial(1, None, True, False)])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "脱敏.json"
            cmd = [sys.executable, "-B", "-I", "-S", "-X", "utf8", track.__file__, path,
                   "--scope", "project-01", "--source", "agents", "--version", "2.2.1"]
            for duplicate in (False, True):
                raw = json.dumps(data)
                if duplicate:
                    raw = raw.replace('"truth":', '"truth":true,"truth":')
                path.write_bytes(raw.encode("utf8"))
                p = subprocess.run(cmd, cwd=tmp, capture_output=True, encoding="utf8", timeout=10)
                self.assertEqual(path.read_bytes(), raw.encode("utf8"))
                self.assertEqual(p.returncode, 2 if duplicate else 0, p.stderr)
                if duplicate:
                    self.assertIn("JSON 字段重复", p.stderr)
                    self.assertEqual(p.stdout, "")
                else:
                    self.assertEqual(json.loads(p.stdout), track.summarize(
                        data, scope="project-01", source="agents", target="2.2.1"))
