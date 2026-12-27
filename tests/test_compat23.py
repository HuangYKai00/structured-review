"""T79 在真实历史台账的临时副本验链、续写及检查保护范围。"""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import compat23


class Compatibility23(unittest.TestCase):
    def test_full_archive_and_independent_counts(self):
        expected = json.loads((compat23.DATA / "compat.json").read_bytes())
        actual = compat23.replay()
        self.assertEqual(actual, expected)
        self.assertEqual([actual[k] for k in ("groups", "history", "extra", "appended")],
                         [15, 120, 3, 15])
        self.assertEqual(actual["cases"]["stopped"]["phase"], "initial")
        self.assertEqual(actual["cases"]["sourceprint"]["revision"], 3)
        self.assertEqual(actual["cases"]["sourceprint"]["verdict"], "待验证")

    def test_digest_and_cost_cannot_substitute_each_other(self):
        expected = [2, compat23.sha256(b"ok").hexdigest()]
        with self.assertRaises(ValueError):
            compat23.check_output("no", expected, "show", len)
        with self.assertRaises(ValueError):
            compat23.check_output("ok", [3, expected[1]], "show", len)

    def test_mutation_outside_new_round_rejected(self):
        with self.assertRaises(ValueError):
            compat23.only_new({"old": "a"}, {"old": "b", "new": "c"}, "new")
        with self.assertRaises(ValueError):
            compat23.only_new({}, {"new": "c", "other": "x"}, "new")
