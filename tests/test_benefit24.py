"""T88 冻结题面、独立判据与自动分支。分词和旧版对照交给 tools/adaptive24.py。"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "structured-review/scripts")]
import adaptive24 as study
from trials23_cases import advance, solve


class Benefit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = study.holdout(solve)
        cls.old = study.legacy(ROOT / "tests/v23eval/trial")

    def test_frozen_cases(self):
        self.assertEqual(study.digest(self.new), "1a1f9baeba4836419a9d8f27d8ffdfa04aa2a7ef92fe77be28007ed73caa05a1")
        self.assertEqual(study.digest(self.old), "7a1e8c2495c48ef6317694c656c16ef9a88af36930215c96cbf16d09babe6f9a")
        rows, gold = self.new
        self.assertEqual(len({row["source"] for row in rows}), 48)
        self.assertEqual(sum(ref["forbidden"] in solve(ref["spec"]) for ref in gold.values()), 32)

    def test_observations_derived_from_public_text(self):
        for rows, gold in (self.old, self.new):
            for row in rows:
                self.assertEqual(set(row), {"id", "source", "rule"})
                target, observe, flags = study.public_inputs(row["source"], row["rule"])
                spec = gold[row["id"]]["spec"]
                names = row["source"].split("。")[0][2::2]
                self.assertEqual(target, spec["target"])
                self.assertEqual(observe, [names[i] for i in spec["observe"]])
                self.assertTrue(flags["reliable"])

    def test_replay_rejects_corrupt_candidates(self):
        rows, gold = self.new
        row = rows[0]
        plan, _, _ = study.produce(row["source"], row["rule"], "full", len)
        ref = gold[row["id"]]
        plan["witness"]["before"][0][0] = not plan["witness"]["before"][0][0]
        with self.assertRaisesRegex(ValueError, "前态"):
            study.inspect(plan, ref, advance, solve, row["source"])
        plan["paths"][0]["edges"] = [next(e for e, item in ref["spec"]["table"].items() if item[0])]
        with self.assertRaisesRegex(ValueError, "无法回放"):
            study.inspect(plan, ref, advance, solve, row["source"])

    def test_counterexample_thresholds(self):
        for data, gates in ((self.old, [48, 46, 43, 48]), (self.new, [32, 31, 29, 32])):
            report = study.evaluate(*data, len, advance, solve)
            for arm, minimum in zip(study.ARMS, gates):
                with self.subTest(arm=arm, questions=len(data[0])):
                    self.assertGreaterEqual(report[arm]["found"], minimum)
                    self.assertEqual(report[arm]["missed"], report[arm]["defect"] - report[arm]["found"])
