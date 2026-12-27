"""对照受控文本、历史独立提取、真实命令与不可可靠提取的材料。"""
from pathlib import Path
import json
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from source_model import parse_source
from paths import generate_paths
from model_pack import unpack_model
from path_brief import restore_brief
from path_pack import unpack_paths


class SourceModel(unittest.TestCase):
    def test_source_precedes_update(self):
        model = parse_source("初值x?y1。K·柜台/核销从0转9要求x=1且y=1，x清零、y置位。")
        self.assertEqual(model["initial"], {"x": None, "y": True})
        self.assertEqual(model["modules"], {"柜台": None})
        edge, = model["edges"]
        self.assertEqual(edge["action"], "柜台/核销")
        self.assertEqual(edge["guard"], {"x": True, "y": True})
        self.assertEqual(edge["set"], {"x": False, "y": True})
        self.assertEqual(edge["evidence"], "K")
        plan = generate_paths(model, target="K", observe=["x", "y"])
        self.assertEqual(plan["witness"]["before"], [[True, True]])
        self.assertEqual(plan["paths"][0]["assumptions"], {"x": True})
        self.assertFalse(plan["summary"]["executed"])

    def test_multiline_keeps_ids_order_and_unreachable_branch(self):
        source = "\ufeff初值m0。\nZ·出库/预约0到3，m置位。\nA·质检/交接3→9要求m=1。D·取消从5转9。\n"
        result = parse_source(source)
        self.assertEqual(result["start"], "0")
        self.assertEqual(result["terminals"], ["9"])
        self.assertEqual(result["requirements"], ["R"])
        self.assertEqual([r["id"] for r in result["edges"]], ["Z", "A", "D"])
        self.assertEqual(result["modules"], {"出库": None, "质检": None})
        self.assertEqual(generate_paths(result)["uncovered"][0]["code"], "unreachable")

    def test_reject_incomplete_or_unmodeled_text(self):
        valid = "初值x0。A·核销0到9。"
        for bad in [
            None, [], "", "请检查订单流程", "初值。A·核销0到9。", "初值x0。", valid[:-1],
            "初值x0。A·核销1到9。", "初值x0。A·核销0到1。", valid + "B·通知9到0。",
            valid + "B·通知0到1。", valid + "B·0到9。", valid + "B·/空模块0到9。",
            valid + "A·重复编号0到9。", valid + "B·提交0到9失败。", valid + "有条件放行。",
            valid + "B·入账从0到9。", valid + "B·入账0转9。", valid + "B·结算从0转9，。",
            valid + "B·忽略此句要求0到9。", valid + "B·提交00到9。", " " * 16384 + valid,
        ]:
            with self.subTest(text=str(bad)[:50]), self.assertRaises(ValueError):
                parse_source(bad)

    def test_reject_ambiguous_guard_or_assignment(self):
        for bad in [
            "初值x0x1。A·允许0到9。", "初值x2。A·允许0到9。",
            *("初值x?。A·确认0到9" + clause + "。" for clause in (
                "要求x=?", "要求x=0或x=1", "要求x=1且x=0", "要求x=1且x=1", "要求z=0",
                "仅当x=1", "要求x=true", "要求x=0，z清零", "，x清零、x置位", "，x置位并扣款",
            ))
        ]:
            with self.subTest(text=bad), self.assertRaises(ValueError):
                parse_source(bad)

    def test_archived_extractions_and_hashes(self):
        paths, modules = list(sys.path), set(sys.modules)
        tool = runpy.run_path(str(ROOT / "tools/audit_source22.py"))
        report = tool["collect"]()
        self.assertEqual(paths, sys.path)
        self.assertFalse({"model_v212", "cases_v212", "packet_v212"} & (set(sys.modules) - modules))
        for group, count in [("holdout", 48), ("stress", 12)]:
            row = report[group]
            self.assertEqual(row["cases"], count)
            for key in ("models", "fingerprints", "archived_plans"):
                self.assertEqual(row[key], 3 * count)
            self.assertEqual(row["matched_plans"], count * 3 * 4)
        self.assertEqual(report["holdout"]["target12"]["visible"], 30)
        self.assertEqual(report["stress"]["target12"]["visible"], 6)
        self.assertEqual(report["stress"]["target24"]["shortest"], 8)


class SourceCommands(unittest.TestCase):
    source = "初值x?。A·柜台/领取从0转1要求x=1。B·确认1到9，x清零。"

    def cli(self, action, *args, text=None, file=False, ok=True):
        with TemporaryDirectory(prefix="受控 文本") as folder:
            raw = self.source if text is None else text
            path = Path(folder) / "流程 原文.txt"
            if file:
                path.write_text(raw, encoding="utf-8-sig")
            initial = {p: p.read_bytes() for p in path.parent.iterdir()}
            cmd = [sys.executable, "-B", "-X", "utf8", SCRIPTS/"review.py",
                   action, path.name if file else "-", *args]
            result = subprocess.run(cmd, cwd=folder, input="" if file else raw,
                                    encoding="utf8", capture_output=True, timeout=10)
            self.assertEqual(initial, {p: p.read_bytes() for p in path.parent.iterdir()})
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        if ok:
            return json.loads(result.stdout)
        self.assertFalse(result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_model_and_target_round_trip(self):
        model = parse_source(self.source)
        self.assertEqual(self.cli("model","--source-text"),model)
        packed = self.cli("model","--source-text","--packed",file=True)
        self.assertEqual(unpack_model(packed),model)
        flags = ("--source-text","--target","B","--observe","x","--brief","--known-model")
        short = self.cli("paths",*flags,packed["key"])
        self.assertEqual(restore_brief(model,short),generate_paths(model,target="B",observe=["x"]))
        self.assertEqual(short["witness"]["before"],[[True]])
        self.assertEqual(short["assumptions"],{"V001":{"x":True}})
        self.assertEqual(self.cli("paths",*flags,"wrong")["model"],model)

    def test_pairs_and_long_text_budget(self):
        model = parse_source(self.source)
        plan = self.cli("paths","--source-text","--pairs","--packed",file=True)
        self.assertEqual(unpack_paths(model,plan),generate_paths(model,pairs=True))
        stress = json.loads((ROOT / "tests/v212eval/stress/cases.json").read_bytes())
        long = next(c["source"] for c in stress if c["id"] == "79")
        args = ("--source-text","--target","E","--observe","a","--observe","b","--brief")
        limited = self.cli("paths",*args,text=long)
        self.assertIn("max_steps",limited["stopped"])
        self.assertNotIn([True,False],limited["witness"]["before"])
        extended = self.cli("paths",*args,"--max-steps","24",text=long)
        pos = extended["witness"]["before"].index([True,False])
        self.assertEqual(len(extended["paths"][pos]),14)
        self.assertFalse(extended["executed"])
        self.assertIn("max_steps",extended["stopped"])

    def test_explicit_mode_only_without_guessing(self):
        self.cli("model",ok=False)
        self.cli("paths","--source-text",text='{"start":"A","states":["A"],"edges":[]}',ok=False)
        for action in ("impact","route","record"):
            err = self.cli(action,"--source-text",ok=False)
            self.assertIn("--source-text",err)
        for raw in ["初值x0。A·确认0到9要求x=?。",self.source+"另有分支。"]:
            self.cli("model","--source-text",text=raw,ok=False)
            self.cli("paths","--source-text","--brief",text=raw,ok=False)
