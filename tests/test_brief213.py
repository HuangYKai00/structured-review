"""T61 复用同版字典时须能无损复原每条链及全部例外。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from model import parse_model
from model_pack import unpack_model
from path_brief import brief_paths, restore_brief
from path_pack import unpack_paths
from paths import generate_paths


class BriefPaths(unittest.TestCase):
    def setUp(self):
        self.model = parse_model((ROOT / "tests/v2eval/example.md").read_text("utf8"))

    def roundtrip(self, model, plan):
        before = deepcopy((model, plan))
        short = brief_paths(model, plan)
        self.assertFalse(short["executed"])
        received = json.loads(json.dumps(short, sort_keys=True))
        with patch("paths._Search.walk", side_effect=AssertionError("不应重新生成路径")):
            restored = restore_brief(model, received)
        self.assertEqual(restored, plan)
        self.assertEqual((model, plan), before)
        self.assertEqual(received, short)
        return short

    def test_six_frozen_tables_keep_metadata_and_edge_identity(self):
        archive = json.loads((ROOT / "tests/v21eval/paths.json").read_bytes())
        self.assertEqual(len(archive), 6)
        for key, text in archive.items():
            packet = json.loads(text)
            model = unpack_model(packet.pop("dictionary"))
            plan = unpack_paths(model, packet)
            short = self.roundtrip(model, plan)
            self.assertEqual(short["paths"], ["".join(row) for row in packet["paths"]])
            for field in packet.keys() - {"paths", "limits"}:
                self.assertEqual(short[field], packet[field])
            limits = {"05": {"max_steps": 2}, "06": {"max_paths": 1}}
            self.assertEqual(short.get("limits"), limits.get(key))

    def test_mixed_ids_repeats_and_unmapped_requirements(self):
        model = self.model
        model["edges"][0]["id"] = '入,|→🚀"'
        model["edges"][2]["id"] = "0"
        model["requirements"].append("未映射")
        data = self.roundtrip(model, generate_paths(model))
        self.assertEqual(data["paths"][0], ['入,|→🚀"', "0", "D", '入,|→🚀"', "B"])
        self.assertEqual(data["failures"], ["0"])
        self.assertEqual(data["uncovered_requirements"], ["未映射"])

    def test_empty_scope_timeout_and_guarded_prefix(self):
        model = self.model
        self.roundtrip(model, generate_paths(model, focus=set()))
        self.roundtrip(model, generate_paths(model, focus={"D"}, max_paths=1))
        clock = iter([0, 1])
        row = self.roundtrip(model, generate_paths(model, time_ms=1, clock=lambda: next(clock)))
        self.assertEqual(row["stopped"], ["time_ms"])

    def test_reject_bad_shape_and_dictionary_mismatch(self):
        data = brief_paths(self.model, generate_paths(self.model))
        changed = deepcopy(self.model)
        changed["edges"][0]["evidence"] = "来源不同"
        with self.assertRaisesRegex(ValueError, "模型字典"):
            restore_brief(changed, data)
        changes = [dict(executed=True), dict(paths="AB"), dict(paths=[None]),
                   dict(paths=["A" * 129]), dict(paths=["A"] * 513),
                   dict(paths=[list(p) for p in data["paths"]]), dict(limits={}),
                   dict(limits=None), dict(limits={"max_steps": 12}), dict(stopped=["max_steps"]),
                   dict(check="过期"), dict(assumptions={}), dict(unknown=True)]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                restore_brief(self.model, dict(data, **change))

    def test_optional_details_are_bound_to_full_result(self):
        plan = generate_paths(self.model)
        for key, value in [("pairs", {"total": 2, "uncovered": [["A", "D"]]}),
                           ("witness", {"target": "B", "status": "found"})]:
            extended = {**plan, key: value}
            data = self.roundtrip(self.model, extended)
            self.assertEqual(data[key], value)
            data[key].clear()
            self.assertTrue(extended[key])
            with self.assertRaises(ValueError):
                restore_brief(self.model, data)
