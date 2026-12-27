"""T53–T55 复核原始答卷、语义映射与三轮一致性，不要求安装分词器。"""
import json
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import complexity
import eval_v211 as trial


class Regression211(unittest.TestCase):
    def test_recompute_new_answers_and_compare_to_original(self):
        scores = trial.load("scores")
        for then, now in (("t", "v"), ("u", "w")):
            before = scores[then]
            self.assertEqual(before, trial.prior.load("final/scores")[then])
            current = scores[now]
            self.assertEqual(len(current["runs"]), 3)
            self.assertEqual(current["grade_drift"], {})
            self.assertEqual(current["level_drift"], [])
            for a, b in zip(before["runs"], current["runs"], strict=True):
                self.assertGreater(min(b["input_tokens"], b["output_tokens"]), 0)
                for k in a.keys() - {"id", "input_tokens", "output_tokens"}:
                    self.assertEqual(a[k], b[k], (b["id"], k))
                b.update(input_tokens=0, output_tokens=0)
            self.assertEqual(current, trial.evaluate(now, lambda _: []))

    def test_budget_and_function_snapshot(self):
        self.assertEqual(complexity.measure(), json.loads((TOOLS.parent / "tests/v24eval/current/complexity.json").read_bytes()))
        self.assertLessEqual(complexity.measure()["summary"]["max"], 10)
        def totals(group):
            inputs = sum(row["input_tokens"] for row in group["runs"])
            return inputs, inputs + sum(row["output_tokens"] for row in group["runs"])
        old = totals(trial.prior.old.old.read("scores")["f"])
        new = totals(trial.load("scores")["w"])
        for current, baseline, cap in zip(new, old, (108, 110), strict=True):
            self.assertLessEqual(100 * current, cap * baseline)
