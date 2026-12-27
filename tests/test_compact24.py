"""V2.3.3 原文与路径同包，逐字、逐字段核对，保留历史格式。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
import review
from path_brief import restore_brief
from source_model import parse_source, expand_source, source_sheet


class SourceSheet(TestCase):
    text = "初值x?y0。A·柜台/确认从0转1要求x=1且y=0，x清零、y置位。B·结束1到9。"

    def cli(self, text, *args):
        out = StringIO()
        with mock.patch("sys.stdin", StringIO(text)), mock.patch("sys.argv", ["review.py", *args]), redirect_stdout(out):
            review.main()
        return json.loads(out.getvalue())

    def test_notation_round_trip(self):
        for text in (self.text, "初值x?。A·柜台/确认0→9要求x=1，x清零。",
                     "\ufeff \n初值z0。  A·到达0到9。 \n",
                     "初值x0z?。A·转交0→1，x置位。 \nB·完结1到9要求z=0。"):
            with self.subTest(text=text):
                parse_source(text)
                short = source_sheet(text)
                self.assertEqual(text, expand_source(short))

    def test_target_sheet_is_brief_plus_source(self):
        args = ("paths", "-", "--target", "A", "--observe", "x", "--observe", "y")
        sheet = self.cli(self.text, *args, "--sheet")
        self.assertEqual(sheet["source"], "初值x?y0;A柜台/确认从0转1x1y0>x0y1;B结束1到9;")
        self.assertEqual(sheet["witness"]["before"], [[True, False]])
        self.assertEqual(sheet["assumptions"], {"V001": {"x": True}})
        self.assertEqual(sheet["partial_end"], {"V001":"1"})
        self.assertFalse(sheet["executed"])
        raw = self.cli(self.text, *args, "--source-text", "--brief")
        self.assertEqual(sheet, dict(raw, source=sheet["source"]))
        model = parse_source(self.text)
        full = review.generate_paths(model, target="A", observe=["x","y"])
        self.assertEqual(restore_brief(model, sheet), full)
        self.assertIn("source", sheet)

    def test_stale_model_gets_full_result_only(self):
        args = ("paths", "-", "--sheet", "--target", "B", "--max-steps", "1")
        data = self.cli(self.text, *args)
        self.assertEqual(data["stopped"], ["max_steps"])
        self.assertEqual(data["limits"], {"max_steps":1})
        self.assertEqual(restore_brief(parse_source(self.text), data)["stopped"], ["max_steps"])
        held = self.cli(self.text, *args, "--known-model", data["model"])
        self.assertNotIn("source", held)
        self.assertEqual(held["check"], data["check"])
        changed = self.text.replace("x清零", "x置位")
        stale = self.cli(changed, *args, "--known-model", data["model"])
        self.assertEqual(stale["model"], parse_source(changed))
        self.assertIn("mapping", stale)

    def test_section_preserves_lines_only_for_selected_text(self):
        src = "旧内容\n```review:保存\n" + self.text + "\n```\n其他内容"
        cmd = ("paths", "-", "--sheet", "--section", "保存")
        view = self.cli(src, *cmd)
        self.assertEqual(view["section"], ["保存", 3, 3])
        self.assertEqual(expand_source(view["plan"]["source"]), self.text)
        with self.assertRaises(ValueError):
            self.cli(src+"\n"+src, *cmd)

    def test_reject_unsound_source_or_plan(self):
        model = parse_source(self.text)
        sheet = self.cli(self.text, "paths", "-", "--sheet")
        for patch in (dict(source=None), dict(source=""), dict(source=sheet["source"].replace("x?", "x0")),
                      dict(source=sheet["source"].replace("y0>", "z0>")), dict(check="0123456789"),
                      dict(paths=["BA"])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                restore_brief(model, dict(sheet, **patch))

    def test_no_grammar_widening(self):
        for text in (self.text.replace("x=1且y=0", "x=1且x=0"), self.text.replace("要求", "仅当"),
                     self.text.replace("x清零", "x?"), self.text.replace("x?y0", "x?x0"),
                     "未经约束的用户描述", json.dumps(parse_source(self.text))):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.cli(text, "paths", "-", "--sheet")
        with self.assertRaises(ValueError):
            self.cli(self.text, "model", "-", "--sheet")
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.cli(self.text, "paths", "-", "--sheet", "--packed")

    def test_unsupported_sheet_raises_instead_of_losing_text(self):
        with self.assertRaises(ValueError):
            source_sheet("简写·后不能还原。")
