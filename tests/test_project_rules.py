"""项目规则只读校验。所有配置与请求均使用临时副本。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
from project_rules import SOURCE, compare_rules, load_rules, path_conflicts


class RuleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="规则 样例 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / SOURCE
        guide = (SKILL / "references/project-rules.md").read_text("utf8")
        self.example = json.loads(re.search(r"```json\n(.+?)\n```", guide, re.S)[1])
        self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))

    def put(self, rules):
        self.path.write_text(json.dumps(rules, ensure_ascii=False), "utf-8-sig")
        return load_rules(self.root)

    def test_optional_without_parent_inheritance(self):
        self.assertIsNone(load_rules(self.root))
        self.assertEqual(compare_rules(None, self.req), dict(source=None, rules=None, conflicts=[]))
        self.assertEqual(self.put({"version": 1}), {"version": 1})
        sub = self.root / "sub"
        sub.mkdir()
        self.assertIsNone(load_rules(sub))

    def test_guide_example_preserves_request(self):
        original = json.dumps(self.req)
        config = self.put(self.example)
        self.assertEqual(compare_rules(config, self.req),
                         dict(source=SOURCE, rules=self.example, conflicts=[]))
        self.assertEqual(json.dumps(self.req), original)

    def test_schema_is_closed(self):
        invalid = [None, True, {}, {"version": True}, {"version": 2}, {"version": 1.0}]
        for key, values in {
            "max_depth": ["admin", False, None],
            "phases": [[], ["initial", "initial"], "initial", ["reopen"]],
            "required_checks": [[{}], self.example["required_checks"] * 2,
                                [dict(id="A", method="manual", expected="结果")]],
            "exclude": ["a", ["."], ["a", "A"], [".."], ["a/../b"], ["*.js"],
                        ["x."], ["/tmp"], ["C:\\work"], ["a:secret"], [r"\\host\share"]],
            "write": [True], "allow_foreground": [True], "command": ["echo forbidden"],
            "restart_authorization": ["自动重启"],
        }.items():
            invalid.extend({"version": 1, key: v} for v in values)
        for rules in invalid:
            with self.subTest(rules=rules), self.assertRaisesRegex(ValueError, SOURCE):
                self.put(rules)

    def test_duplicate_or_unreadable_config(self):
        for raw in ('{"version":1,"version":1}', '{', '{"version":1,"required_checks":[{"id":"x","id":"y"}]}'):
            self.path.write_text(raw, "utf8")
            with self.assertRaisesRegex(ValueError, SOURCE):
                load_rules(self.root)
        self.path.unlink()
        self.path.mkdir()
        with self.assertRaisesRegex(ValueError, SOURCE):
            load_rules(self.root)

    def test_exclusions_use_path_segments(self):
        for name in (".", "data", "data/private", "BUILD/", r"Data\PRIVATE\secret", "build/log/1"):
            conflicts = path_conflicts(self.example, [name])
            self.assertTrue(conflicts, name)
            self.assertIn(SOURCE, conflicts[0])
        self.assertEqual(path_conflicts(self.example, ["build2", "data/public", "private", "data/private2"]), [])
        self.assertEqual(path_conflicts(None, ["build"]), [])

    def test_all_conflicts_report_both_sources(self):
        rules = self.put(dict(self.example, phases=["acceptance"], max_depth="quick"))
        item = self.req["checks"][0]
        item.update(required=False, method="runtime", expected="不同承诺")
        self.req.update(paths=["build/out"])
        conflicts = compare_rules(rules, self.req)["conflicts"]
        self.assertEqual(len(conflicts), 6)
        self.assertTrue(all(SOURCE in c and "请求" in c for c in conflicts))
        for term in ("exclude", "phase", "depth", "必要条件", "expected", "method"):
            self.assertIn(term, " ".join(conflicts))

    def test_no_method_substitution_or_implicit_grant(self):
        self.example["required_checks"][0]["method"] = "foreground"
        item = self.req["checks"][0]
        item.update(required=True, method="foreground", observed="runtime", result="pass")
        self.assertIn("observed", compare_rules(self.example, self.req)["conflicts"][0])
        item.update(result="fail")
        self.assertIn("observed", compare_rules(self.example, self.req)["conflicts"][0])
        item.update(result="pending")
        self.assertEqual(compare_rules(self.example, self.req)["conflicts"], [])
        self.assertNotIn("allow_foreground", self.req)
        item.update(result="excluded")
        self.assertTrue(compare_rules(self.example, self.req)["conflicts"])
        for checks in ([], [item, item]):
            self.assertTrue(compare_rules(self.example, dict(self.req, checks=checks))["conflicts"])

    def test_depth_cannot_raise_explicit_request(self):
        self.req["depth"] = "quick"
        self.assertFalse(compare_rules(self.example, self.req)["conflicts"])
        self.assertEqual(self.req["depth"], "quick")
        for depth in ("deep", "admin", False):
            self.assertTrue(compare_rules(self.example, dict(self.req, depth=depth))["conflicts"])

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "review.py", *args],
                                cwd=self.root, capture_output=True, encoding="utf8")
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertIn(SOURCE, result.stderr)
            return None
        return json.loads(result.stdout)

    def test_cli_does_not_rewrite_earlier_decisions(self):
        shutil.copytree(ROOT / "tests/fixtures/v1.0.2", self.root, dirs_exist_ok=True)
        original = self.cli("show", "retry")
        request = self.root / "input.json"
        request.write_text(json.dumps(dict(original["request"], phase="regression", revision=1)), "utf8")
        self.put(dict(self.example, phases=["initial"]))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(self.cli("rules")["source"], SOURCE)
        self.assertTrue(self.cli("rules", "input.json")["conflicts"])
        self.cli("scan", "retry", "data", code=2)
        for action in ("preview", "record"):
            self.cli(action, "retry", "input.json", code=2)
        self.assertEqual(self.cli("show", "retry"), original)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_cli_compatible_rules_allow_original_lifecycle(self):
        self.put(self.example)
        for name in self.req["paths"]:
            shutil.copyfile(ROOT / "tests/fixtures/v1.0.2" / name, self.root / name)
        self.req["token"] = self.cli("scan", "import", *self.req["paths"])["token"]
        request = self.root / "输入.json"
        request.write_text(json.dumps(self.req), "utf8")
        self.assertEqual(self.cli("rules", request.name)["conflicts"], [])
        preview = self.cli("preview", "import", request.name)
        self.assertEqual(preview["verdict"], "不通过")
        self.assertFalse((self.root / "reviews").exists())
        saved = self.cli("record", "import", request.name)
        self.assertEqual(saved["verdict"], preview["verdict"])
        self.assertEqual(saved["issues"][0]["id"], "F-001")
        self.path.write_text('{"version":1,"write":true}', "utf8")
        self.assertEqual(self.cli("show", "import"), saved)
        self.cli("rules", code=2)
