"""T42 在已有模型字典上核对压缩计划的往返与错配拒绝。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from model import normalize, parse_model
from model_pack import pack_model
from path_pack import pack_paths, unpack_paths
from paths import compact_paths, generate_paths
from snapshot import digest


def example():
    return parse_model((ROOT / "tests/v2eval/example.md").read_text("utf8"))


class PathPack(unittest.TestCase):
    def roundtrip(self, model, raw):
        saved = deepcopy((model, raw))
        data = pack_paths(model, raw)
        self.assertEqual(data["model"], digest(model)[:16])
        self.assertFalse(data["executed"])
        # 字典键的传输顺序不可靠，路径和覆盖顺序必须可重建。
        received = json.loads(json.dumps(data, sort_keys=True))
        with patch("paths._Search.walk", side_effect=AssertionError("还原时禁止重新搜索")):
            self.assertEqual(unpack_paths(model, received), raw)
        self.assertEqual(saved, (model, raw))
        return data

    def test_twelve_models_match_archived_full_plans(self):
        cases = json.loads((ROOT / "tests/v2eval/cases.json").read_text("utf8"))
        original = json.loads((ROOT / "tests/v202eval/paths-v2.0.2.json").read_text("utf8"))["standard"]
        self.assertEqual(len(cases), 12)
        for case in cases:
            with self.subTest(case=case["id"]):
                raw = original[case["id"]]
                data = self.roundtrip(normalize(case["model"]), raw)
                self.assertLess(len(json.dumps(data)), len(json.dumps(compact_paths(raw))))
                self.assertEqual(data.get("uncovered", {}), {r["id"]: r["code"] for r in raw["uncovered"]})

    def test_repeated_steps_failure_unknown_and_symbol_ids(self):
        model = example()
        model["edges"][0]["id"] = '入,|→🚀"'
        model["edges"][2]["id"] = "0"
        model["requirements"].append("未映射")
        data = self.roundtrip(model, generate_paths(model))
        self.assertEqual(data["paths"][0], ['入,|→🚀"', "0", "D", '入,|→🚀"', "B"])
        self.assertEqual(data["failures"], ["0"])
        self.assertEqual(data["uncovered_requirements"], ["未映射"])
        self.assertEqual(data["assumptions"], {"V001":{"有权":True}, "V002":{"有权":False},
                                                "V003":{"有权":True}})

    def test_focus_prefix_exit_and_empty_scope(self):
        model = example()
        for scope in (set(), {"D"}, {"A","D","F"}):
            data = self.roundtrip(model, generate_paths(model, focus=scope, max_paths=1))
            self.assertEqual(data["focus"], [e["id"] for e in model["edges"] if e["id"] in scope])
            if scope == {"D"}:
                self.assertEqual(data["paths"], [["A","C","D","A","B"]])

    def test_all_budget_reasons_survive(self):
        model = example()
        short = self.roundtrip(model, generate_paths(model, max_steps=1))
        self.assertIn("max_steps", short["stopped"])
        self.assertIn("处理中", short["partial_end"].values())
        self.assertEqual(short["limits"]["max_steps"], 1)
        few = self.roundtrip(model, generate_paths(model, max_paths=1))
        self.assertIn("max_paths", few["stopped"])
        clock = iter([0, 1])
        timeout = self.roundtrip(model, generate_paths(model, time_ms=1, clock=lambda: next(clock)))
        self.assertEqual(timeout["stopped"], ["time_ms"])
        with patch("paths.MAX_EXPANSIONS", 1):
            capped = self.roundtrip(model, generate_paths(model))
            self.assertIn("work_limit", capped["stopped"])

    def test_inconsistent_details_rejected(self):
        model = example()
        raw = generate_paths(model)
        data = pack_paths(model, raw)
        for change in [dict(executed=True), dict(assumptions={}), dict(variants=[7,8]),
                       dict(stopped=["max_steps"]), dict(variants=[True,7]), dict(failures=[]),
                       dict(partial_end={"V001":"处理中"}), dict(uncovered={"A":"guard"}),
                       dict(paths=[["A","?"]]), dict(paths=[[]]), dict(limits=None),
                       dict(paths=[["C"]]), dict(extra="未定义"), dict(check="")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                unpack_paths(model, dict(data, **change))
        for field in data:
            with self.subTest(field=field), self.assertRaises(ValueError):
                unpack_paths(model, {k:v for k,v in data.items() if k != field})
        raw["summary"]["executed"] = True
        with self.assertRaises(ValueError):
            pack_paths(model, raw)

    def test_mismatched_dictionary_or_invalid_guard_rejected(self):
        model = example()
        data = pack_paths(model, generate_paths(model))
        altered = deepcopy(model)
        altered["initial"]["有权"] = False
        for other in [None, {}, altered, dict(model, edges=model["edges"][::-1])]:
            with self.assertRaises(ValueError):
                unpack_paths(other, data)
        with self.assertRaisesRegex(ValueError, "守卫冲突"):
            unpack_paths(altered, dict(data, model=digest(altered)[:16]))

    def test_embedded_dictionary_and_no_aliasing(self):
        model = example()
        raw = generate_paths(model, max_paths=1)
        expected = deepcopy(raw)
        data = dict(pack_paths(model, raw), dictionary=pack_model(model))
        original = deepcopy(data)
        restored = unpack_paths(model, data)
        self.assertEqual(restored, raw)
        restored["stopped"].clear()
        self.assertEqual(data, original)
        other = deepcopy(model)
        other["edges"][0]["action"] = "已变更"
        for dictionary in [None, {}, pack_model(other)]:
            with self.assertRaises(ValueError):
                unpack_paths(model, dict(data, dictionary=dictionary))
        data["paths"][0].clear()
        data["limits"].clear()
        self.assertEqual(raw, expected)
