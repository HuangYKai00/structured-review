"""T76 保证真值可重建、题面未串组、反例可执行、未交卷时不估算得分。"""
from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import trials23 as q
import trials23_cases as design
import trials23_score as scoring


class TrialTests(unittest.TestCase):
    def test_freeze(self):
        cases, gold = design.corpus()
        self.assertEqual(q.read("cases"), cases)
        self.assertEqual(q.read("gold"), scoring.canonical(gold))
        self.assertEqual(Counter(c["kind"] for c in cases), dict.fromkeys(design.KINDS, 20))
        self.assertEqual(len({c["source"] for c in cases}), 120)
        self.assertEqual({r["label"] for r in gold.values()}, {"P0", "P1", "P2", "P3", "N", "R"})
        for arm in "abd":
            scoring.check_arm(arm)

    def test_order(self):
        for n in "123":
            for batch in (1, 2):
                rows = q.order("a"+n, batch)
                self.assertEqual(len(rows), 60)
                for arm in "bcd":
                    self.assertEqual(rows, q.order(arm+n, batch))
                self.assertNotIn(" 候选", q.packet("a"+n, batch))
        self.assertNotEqual(q.order("a1", 1), q.order("a2", 1))

    def test_proof(self):
        for ref in q.read("gold").values():
            label, level, evidence = ref["label"], ref["level"], ref["proof"]
            self.assertTrue(scoring.judge(ref, ["101", label, level, evidence])["success"])
            self.assertFalse(scoring.judge(ref, ["101", label, level, ""])["success"])
            self.assertFalse(scoring.judge(ref, ["101", label, "?", evidence])["success"])
            if "spec" in ref and label.startswith("P"):
                self.assertFalse(scoring.replay(ref["spec"], evidence[:-1]) == ref["forbidden"])
                self.assertIsNone(scoring.replay(ref["spec"], evidence + evidence))
            if "spec" in ref and label == "N":
                self.assertTrue(scoring.proof(ref, label, ",".join(reversed(evidence.split(",")))))
                self.assertFalse(scoring.proof(ref, label, evidence+","+evidence))

    def test_missing_or_duplicate(self):
        for text in ("", "101|N|-|00\n101|N|-|00", "999|N|-|00"):
            with self.assertRaises(ValueError):
                scoring.split_answers(text, {"101", "102"})
        with self.assertRaises(ValueError):
            scoring.split_answers("101|N|-|00", {"101", "102"})

    def test_machine(self):
        expected = dict(a=0, b=60, d=100)
        for arm in "abd":
            result = scoring.machine(arm)
            self.assertEqual(result["modeled"], expected[arm])
            self.assertEqual(result["defects"], 60)
            self.assertEqual(result["total"], 100)
            self.assertGreaterEqual(result["defects"], result["counterexamples"])
