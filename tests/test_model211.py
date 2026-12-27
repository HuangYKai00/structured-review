"""T55 必填值在 Markdown 解析阶段阻断，其他输入格式沿用原约定。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from model import missing_mappings, parse_model

HEADER = "入口：A\n终点：Z\n需求：R\n起点|动作|到达|需求\n"


class ModelInput211(unittest.TestCase):
    def test_missing_states_never_form_a_path(self):
        broken = HEADER + "A|提交|-|R\n-|完成|Z|R"
        with TemporaryDirectory() as folder:
            for command in ("model", "paths"):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", SCRIPTS / "review.py", command, "-", "--packed"],
                    cwd=folder, input=broken, capture_output=True, encoding="utf8", timeout=15)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertRegex(result.stderr, "第 5 行.*到达")
                self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_physical_line_and_required_column(self):
        header = "\ufeff\n# 例子\n\n入口：A\n终点：Z\n需求：R\n|动作|需求|编号|到达|起点|\n|:---|---|---|---|---:|\n"
        for empty in ("", "  ", " - "):
            with self.assertRaisesRegex(ValueError, "第 4 行.*入口"):
                parse_model(header.replace("入口：A", "入口：" + empty) + "|提交|R|E1|Z|A|")
            for column, value in (("编号", "E1"), ("起点", "A"), ("到达", "Z"), ("动作", "提交")):
                row = "|提交|R|E1|Z|A|".replace(value, empty)
                with self.subTest(column=column, empty=empty), self.assertRaisesRegex(ValueError, "第 9 行.*"+column):
                    parse_model(header + row, diagram=True)

    def test_inferred_identifier_and_optional_gaps(self):
        model = parse_model(HEADER.replace("终点：Z", "终点：-").rstrip() + "|失败|守卫|写入|模块|证据\n"
                            "A|重新-提交|Z|-|-|-|-|-|-")
        self.assertEqual(model["edges"], [dict(id="E001", action="重新-提交", to="Z", requirements=[],
                                                failure=False, guard={}, set={}, modules=[], evidence="",
                                                **{"from": "A"})])
        self.assertEqual(missing_mappings(model), dict(edges_without_requirements=["E001"],
                                                      unmapped_requirements=["R"], declared_terminals=False))

    def test_json_dash_is_literal_in_legacy_and_v2(self):
        legacy = dict(start="-", states=["-", "Z"], edges=[{"from": "-", "action": "-", "to": "Z"}])
        self.assertEqual(parse_model(json.dumps(legacy), diagram=True), legacy)
        current = parse_model(json.dumps(legacy))
        current["edges"][0]["id"] = "-"
        self.assertEqual(parse_model("\n" + json.dumps(current)), current)
