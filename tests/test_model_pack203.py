"""精简模型在真实 JSON 边界的还原、缺口及错配检查。"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from model import normalize
from model_pack import pack_model, unpack_model
from snapshot import digest, parse_input


def sample():
    return dict(
        version=2, start="待办", states=["待办", "失败", "完成", "隔离"], terminals=["完成"],
        initial={"可写": None, "重试": False}, requirements=["R1","R2"],
        modules={"入口": ["服务"], "服务": None},
        edges=[
            {"id":"a#1", "from":"待办", "to":"失败", "action":"提交", "guard":{"可写":False},
             "failure":True, "requirements":["R1","R2"], "evidence":"第 1 行\n原始证据",
             "modules":["入口"]},
            {"id":"再,试", "from":"失败", "to":"待办", "action":"重试", "requirements":[],
             "set":{"可写":True,"重试":True}},
            {"id":"[b]", "from":"待办", "to":"完成", "action":"提交",
             "requirements":["R2","R1"], "guard":{"可写":True}, "set":{"重试":False}},
        ])


class ModelPack203(unittest.TestCase):
    def roundtrip(self, model):
        before = deepcopy(model)
        original = normalize(model)
        packed = pack_model(model)
        self.assertEqual(packed, pack_model(original))
        self.assertEqual(packed["key"], digest(original)[:16])
        packet = parse_input(json.dumps(packed, ensure_ascii=False))
        self.assertEqual(unpack_model(packet), original)
        self.assertEqual(packet, packed)
        self.assertEqual(model, before)
        return packed

    def test_twelve_preserved_models(self):
        cases = json.loads((ROOT/"tests/v2eval/cases.json").read_text("utf8"))
        self.assertEqual(len(cases), 12)
        for case in cases:
            with self.subTest(case=case["id"]):
                original = case["model"]
                packed = self.roundtrip(original)
                self.assertLess(len(json.dumps(packed)), len(json.dumps(original)))
                self.assertEqual([row[0] for row in packed["edges"]], [e["id"] for e in original["edges"]])

    def test_unknown_dependencies_empty_mappings_and_order(self):
        source = sample()
        packet = self.roundtrip(source)
        self.assertEqual(packet["edges"][0][:4], ["a#1", "待办", "提交", "失败"])
        self.assertNotIn("requirements", packet["edges"][0][4])
        self.assertEqual(packet["edges"][1][4]["requirements"], [])
        self.assertEqual(packet["edges"][2][4]["requirements"], ["R2","R1"])
        self.assertIsNone(packet["modules"]["服务"])
        self.assertEqual(packet["states"][-1], "隔离")
        restored = unpack_model(packet)
        restored["states"].pop()
        self.assertNotEqual(packet["states"], restored["states"])
        packet["edges"][0][4]["guard"].clear()
        self.assertEqual(source["edges"][0]["guard"], {"可写":False})

    def test_legacy_and_no_declared_terminal(self):
        raw = dict(start="A",states=["A","B"],edges=[{"from":"A","to":"B","action":"进入"}])
        packed = self.roundtrip(raw)
        self.assertEqual(packed["edges"], [["E001","A","进入","B"]])
        self.assertEqual(packed["terminals"], [])
        self.assertEqual(self.roundtrip(dict(raw,edges=[]))["edges"], [])

    def test_malformed_or_stale_dictionary(self):
        original = pack_model(sample())
        changes = [
            lambda p:p.pop("key"), lambda p:p.pop("terminals"), lambda p:p.pop("requirements"),
            lambda p:p.update(version=2), lambda p:p.update(extra=1), lambda p:p["states"].pop(),
            lambda p:p["edges"].reverse(), lambda p:p["edges"].pop(),
            lambda p:p["edges"].append(p["edges"][0]), lambda p:p["edges"][0].append({}),
            lambda p:p["edges"][0].pop(2), lambda p:p["edges"][0][4].pop("failure"),
            lambda p:p["edges"][1][4].update(id="X"), lambda p:p["edges"][1][4].update(extra=True),
            lambda p:p["edges"][1][4].pop("requirements"), lambda p:p["edges"][1].pop(),
            lambda p:p["edges"][0].__setitem__(2, "另一个动作"),
        ]
        for i, change in enumerate(changes):
            bad = deepcopy(original)
            change(bad)
            with self.subTest(change=i), self.assertRaises(ValueError):
                unpack_model(bad)
        for bad in (None, [], {}, {"edges":[None]}, {"edges":[["A","B","C"]]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                unpack_model(bad)
        with self.assertRaisesRegex(ValueError, "重复字段"):
            parse_input('{"edges":[["a","A","提交","B",{"failure":true,"failure":false}]]}')
