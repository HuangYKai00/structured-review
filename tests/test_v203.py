"""V2.0.3 同题、同模型与历史兼容。分词由开发工具另行实测。"""
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eval_v203 as assessment
import path_benchmark
from model import normalize
from model_pack import pack_model, unpack_model
from path_pack import pack_paths, unpack_paths
from paths import generate_paths
from report import render
from review import read_history


class Regression203(unittest.TestCase):
    def test_nine_groups_keep_original_show_and_report(self):
        expected = assessment.read("baseline")["ledger"]
        groups = sorted(p for p in (ROOT / "tests/fixtures").glob("v*/reviews/*")
                        if p.parent.parent.name != "v2.0.3")
        self.assertEqual({g.name for g in groups}, set(expected))
        self.assertEqual(len(groups), 9)
        history = []
        for folder in groups:
            row = read_history(folder.parent.parent.resolve(), folder.resolve(), history, for_append=True)
            for name, body in (("show", json.dumps(row, ensure_ascii=False, indent=2)), ("report", render(row))):
                actual = hashlib.sha256((body + "\n").encode()).hexdigest()
                self.assertEqual(actual, expected[folder.name][name][1], (folder, name))
        self.assertEqual(len(history), 16)

    def test_model_and_path_roundtrip_against_previous_version(self):
        plans = assessment.previous.read("paths-v2.0.2")["standard"]
        self.assertEqual(len(plans), 12)
        for case in assessment.old.read("cases"):
            with self.subTest(case=case["id"]):
                packet = assessment.bundled(case["model"])
                model = unpack_model(packet["dictionary"])
                self.assertEqual(model, normalize(case["model"]))
                self.assertEqual(unpack_paths(model, packet), plans[case["id"]])

    def test_focused_pressure_plans_are_lossless(self):
        plans = assessment.previous.read("paths-v2.0.2")["focus"]
        self.assertEqual(len(plans), 4)
        for name, expected in plans.items():
            with self.subTest(case=name):
                model = normalize(path_benchmark.pressure(name))
                plan = generate_paths(model, focus={"hit"}, max_paths=1,
                                      max_steps=7 if name == "short" else 12, clock=lambda: 0)
                restored = unpack_paths(unpack_model(pack_model(model)), pack_paths(model, plan))
                self.assertEqual(restored, expected)

    def test_review_quality_and_evidence_replay(self):
        frozen = (assessment.DATA / "v2.0.3.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(frozen.encode()).hexdigest(),
                         "9a8b67dcd86808ac232a351b1fc31058837c14616baac427c012d4fda690f9d4")
        archive = assessment.read("scores")
        for arm in "nopq":
            if arm in "no":
                self.assertEqual(archive[arm], assessment.previous.read("scores")[arm])
            for row in archive[arm]["runs"]:
                self.assertGreater(min(row["input_tokens"], row["output_tokens"]), 0)
                row.update(input_tokens=0, output_tokens=0)
            result = assessment.evaluate(arm, lambda _: [])
            self.assertEqual(result, archive[arm])
            self.assertEqual(len(result["runs"]), 3)
            self.assertFalse(result["grade_drift"] or result["level_drift"])
            for row in result["runs"]:
                self.assertFalse(row["grade_errors"] or row["deviations"] or row["clean_flagged"])
                self.assertEqual(row["counts"]["hit"], 31 if arm in "np" else 8)
                self.assertEqual((row["rates"]["miss"], row["rates"]["false_share"]), (0, 0))
                if arm in "oq":
                    self.assertEqual(sum(row["chains"].values()), 6)
                else:
                    self.assertEqual(row["e3_source_prefix"], {"26.1":"所给记录", "34.1":"所给记录"})

    def test_specialist_input_and_total_budgets(self):
        def totals(arm):
            runs = arm["runs"]
            self.assertEqual(len(runs), 3)
            inputs = sum(r["input_tokens"] for r in runs)
            return inputs, inputs + sum(r["output_tokens"] for r in runs)

        baseline = totals(assessment.old.read("scores")["f"])
        data = assessment.read("scores")
        before, after = totals(data["o"]), totals(data["q"])
        for prior, current, ref, percent in zip(before, after, baseline, (108, 110)):
            self.assertLess(current, prior)
            self.assertLessEqual(100 * current, ref * percent)

    def test_input_and_command_costs_are_separate(self):
        costs = assessment.read("costs")
        self.assertEqual(costs["ledger_checks"], dict.fromkeys(assessment.read("baseline")["ledger"], 7))
        self.assertEqual(len(costs["commands"]), 12)
        self.assertLess(costs["input"]["packed"], costs["input"]["raw"])
        for old, new in (("model","packed_model"), ("paths","bundled"), ("compact","packed_paths")):
            for key in (old, new):
                self.assertEqual(costs["totals"][key], sum(row[key] for row in costs["commands"].values()))
            self.assertLess(costs["totals"][new], costs["totals"][old])
