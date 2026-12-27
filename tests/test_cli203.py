"""V2.0.3 真实命令行往返与台账只读契约。只操作临时项目副本。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from model import missing_mappings
from model_pack import unpack_model
from path_pack import unpack_paths


class PackedCommands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "历史 项目"
        shutil.copytree(ROOT / "tests/fixtures/v2.0.2", self.project)
        self.source = "导入 流程.md"
        shutil.copyfile(ROOT / "tests/v2eval/example.md", self.project / self.source)
        self.before = self.files()

    def files(self):
        return {p.relative_to(self.project): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.project.rglob("*") if p.is_file()}

    def tearDown(self):
        self.assertEqual(self.files(), self.before)

    def cli(self, *args, stdin="", code=0):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", SCRIPTS / "review.py", *args],
            cwd=self.project, capture_output=True, encoding="utf8", timeout=15,
            input=stdin if isinstance(stdin, str) else json.dumps(stdin, ensure_ascii=False),
        )
        self.assertEqual(result.returncode, code, (args, result.stderr))
        if code:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            return
        return result.stdout if args[0] == "report" else json.loads(result.stdout)

    def test_dictionary_roundtrip_and_reuse(self):
        model = self.cli("model", self.source)
        dictionary = self.cli("model", self.source, "--packed")
        self.assertEqual(unpack_model(dictionary), model)
        original = self.cli("paths", self.source)
        bundled = self.cli("paths", self.source, "--packed")
        self.assertEqual(bundled["dictionary"], dictionary)
        self.assertEqual(bundled["model"], dictionary["key"])
        restored = unpack_paths(model, bundled)
        self.assertEqual(dict(restored, model=model, mapping=missing_mappings(model)), original)
        lean = self.cli("paths", self.source, "--packed", "--known-model", dictionary["key"])
        self.assertNotIn("dictionary", lean)
        self.assertEqual(dict(lean, dictionary=dictionary), bundled)
        self.assertEqual(unpack_paths(model, lean), restored)

    def test_packed_model_as_input_preserves_limits_and_rejects_corruption(self):
        dictionary = self.cli("model", self.source, "--packed")
        for flags in ((), ("--compact",), ("--packed", "--known-model", dictionary["key"])):
            with self.subTest(flags=flags):
                opts = ("--max-steps", "1", *flags)
                expected = self.cli("paths", self.source, *opts)
                self.assertIn("max_steps", expected["stopped"])
                self.assertEqual(self.cli("paths", "-", *opts, stdin=dictionary), expected)
        dictionary["edges"].pop()
        self.cli("paths", "-", "--packed", stdin=dictionary, code=2)

    def test_changed_model_falls_back_to_full_current_output(self):
        known = self.cli("model", self.source, "--packed")["key"]
        model = self.cli("model", self.source)
        # 边号不变，语义变化。不能把新路径交给旧字典解释。
        model["edges"][0]["action"] = "改用服务端核验"
        fallback = self.cli("paths", "-", "--packed", "--known-model", known, stdin=model)
        self.assertEqual(fallback, self.cli("paths", "-", stdin=model))
        self.assertEqual(fallback["model"], model)
        self.assertIn("mapping", fallback)
        self.assertFalse(fallback["summary"]["executed"])

    def test_conflicting_and_misplaced_flags_fail_cleanly(self):
        for args in (("paths", self.source, "--compact", "--packed"),
                     ("paths", self.source, "--compact", "--known-model", "old"),
                     ("paths", self.source, "--known-model", "old"),
                     ("model", self.source, "--packed", "--known-model", "old"),
                     ("show", "trace", "--packed"), ("summary", "trace", "--blocking"),
                     ("report", "trace", "--compact")):
            with self.subTest(args=args):
                self.cli(*args, code=2)

    def test_trace_blocking_is_optional_and_retains_three_rounds(self):
        history = [json.loads(p.read_bytes())
                   for p in sorted((self.project / "reviews/trace").glob("R*.json"))]
        self.assertEqual([(r["revision"], r["issues"][0]["state"], r["verdict"]) for r in history],
                         [(1, "open", "不通过"), (2, "closed", "通过"), (3, "open", "不通过")])
        default = self.cli("report", "trace")
        extra = self.cli("report", "trace", "--blocking")
        self.assertNotIn("登记阻塞", default)
        self.assertIn("登记阻塞　是", extra)
        self.assertEqual([s for s in extra.splitlines() if "登记阻塞" not in s], default.splitlines())
        self.assertEqual(self.cli("report", "trace"), default)
        self.assertEqual(self.cli("show", "trace"), history[-1])
        self.assertEqual(self.cli("patterns", "trace")["recurrences"], 1)
