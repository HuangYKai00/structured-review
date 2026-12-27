"""V2.0 独立建模、只读验证和跨版本续写。历史样本仅在临时目录里操作。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
sys.path.insert(0, str(ROOT / "tools"))
import eval_v2
from model import parse_model, normalize, missing_mappings
from paths import generate_paths

TABLE = (ROOT / "tests/v2eval/example.md").read_text("utf8")
OLD = dict(start="A", states=["A", "B"], edges=[{"from":"A", "to":"B", "action":"提交"}])


class ModelTests(unittest.TestCase):
    def test_readable_table_roundtrip(self):
        model = parse_model("\ufeff" + TABLE)
        self.assertEqual(model["states"], ["待导入", "处理中", "已完成", "待重试", "已取消"])
        self.assertIsNone(model["initial"]["有权"])
        self.assertEqual(model["edges"][2]["set"], {"已核验": False})
        self.assertTrue(model["edges"][2]["failure"])
        self.assertEqual(model, parse_model(json.dumps(model)))
        self.assertEqual(missing_mappings(model)["unmapped_requirements"], [])

    def test_legacy_without_assumed_terminal(self):
        self.assertEqual(parse_model(json.dumps(OLD), diagram=True), OLD)
        model = normalize(OLD)
        self.assertFalse(missing_mappings(model)["declared_terminals"])
        self.assertEqual(missing_mappings(model)["edges_without_requirements"], ["E001"])
        self.assertFalse(generate_paths(model)["paths"][0]["terminal"])

    def test_review_from_extracted_table(self):
        model = parse_model((eval_v2.DATA / "extracted.md").read_text("utf8"))
        plan = generate_paths(model)
        self.assertEqual(len(model["states"]), 4)
        self.assertFalse(model["modules"])
        self.assertEqual(plan["summary"]["covered_edges"], 6)
        self.assertTrue(all(p["assumptions"] == {"登录":True} for p in plan["paths"]))
        self.assertIn(["E1","E3","E5","E6","E2"], [p["edges"] for p in plan["paths"]])
        self.assertIn(["E1","E3","E4","E2"], [p["edges"] for p in plan["paths"]])

    def test_reject_dangling_or_malformed(self):
        model = parse_model(TABLE)
        for field, invalid in (("id", "B"), ("from", "已完成"), ("to", "C"), ("action", ""),
                               ("guard", {"有权": 1}), ("guard", {"有权": None}), ("set", {"未知": True}),
                               ("requirements", ["R4"]), ("modules", ["外部"]), ("failure", "否"),
                               ("eval", "true"), ("evidence", 123)):
            with self.subTest(field=field, invalid=invalid), self.assertRaises(ValueError):
                other = deepcopy(model)
                other["edges"][0][field] = invalid
                normalize(other)
        for invalid in (dict(start="X"), dict(terminals=["X"]), dict(initial={"有权": 1}),
                        dict(modules={"导入页":["不存在"]}), dict(version=True), dict(states=["A","A"]),
                        dict(initial={str(i): True for i in range(257)}), dict(extra=0)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize({**model, **invalid})

    def test_no_silent_parse_loss(self):
        for value in ("用户提交后可以撤销。", '{"start":"A","start":"B"}', TABLE + "\n遗漏分支",
                      TABLE.replace("动作", "操作"), TABLE.replace("有权=?", "有权=1"),
                      TABLE.replace("有权=?", "有权=?,有权=false"), TABLE.replace("否", "未知"),
                      TABLE.replace("入口：", "状态：待导入\n入口："), TABLE.replace("已核验=true", "已核验=?")):
            with self.assertRaises(ValueError):
                parse_model(value)

    def test_minimal_table_and_unmapped(self):
        table = "入口：A\n终点：B\n需求：R\n起点|动作|到达|需求|证据\nA|提交|B|-|-"
        model = parse_model(table)
        self.assertEqual(model["edges"][0]["evidence"], "")
        self.assertEqual(missing_mappings(model)["unmapped_requirements"], ["R"])
        self.assertEqual(generate_paths(model)["summary"]["uncovered_requirements"], ["R"])

    def test_hash_id_is_not_a_heading(self):
        table = "# 测试\n入口：A\n终点：B\n需求：R\n编号|起点|动作|到达|需求\na|A|完成|B|R\n#2|A|取消|B|R"
        self.assertEqual(generate_paths(parse_model(table))["covered"], ["a", "#2"])

    def test_frozen_resources_and_path_suite(self):
        docs = eval_v2.read("v2.0")
        self.assertEqual(set(docs), {*eval_v2.prior.read_paths(), "references/modeling.md"})
        frozen = (eval_v2.DATA / "v2.0.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(frozen.encode()).hexdigest(),
                         "5a2514ecdaf6aebe4eebb2e0cac470af78015e10ccce46786d719d0afe062c26")
        cases = eval_v2.read("cases")
        self.assertEqual({c["id"] for c in cases}, set(eval_v2.read("gold")))
        blocked = {"02":"e6", "03":"e5", "06":"e7", "10":"e5"}
        for case in cases:
            result = generate_paths(normalize(case["model"]))
            self.assertFalse(result["stopped"])
            self.assertEqual(result["summary"]["covered_variants"], result["summary"]["reachable_variants"])
            self.assertEqual({e["id"]:e["code"] for e in result["uncovered"]},
                             {blocked[case["id"]]:"guard"} if case["id"] in blocked else {})
            # 对照金标直接比较动作链，允许前缀之后再补终点。
            if case["id"] in {"01", "04", "05", "07", "09", "12"}:
                note = eval_v2.read("gold")[case["id"]]["note"]
                chain = note.split("，")[0].split("。")[0].split("→")
                self.assertTrue(any(p["edges"][:len(chain)] == chain for p in result["paths"]))

    def test_replay_scored_answers(self):
        scores = eval_v2.read("scores")
        for arm in "dhfieg":
            current = eval_v2.evaluate(arm, lambda _: [])
            frozen = scores[arm]
            for r in frozen["runs"]:
                self.assertGreater(r["input_tokens"], 0)
                self.assertGreater(r["output_tokens"], 0)
                r.update(input_tokens=0, output_tokens=0)
            self.assertEqual(current, frozen)
            if arm in "fi":
                self.assertTrue(all(len(r["counterexamples"]) == 6 for r in current["runs"]))


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "测试 项目"
        shutil.copytree(ROOT / "tests/fixtures/v1.1", self.root)
        self.first = self.root / "reviews/calibrated/R000001.json"

    def cli(self, *args, data="", code=0):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SKILL/"scripts/review.py", *args],
                              cwd=self.root, input=data if isinstance(data, str) else json.dumps(data),
                              encoding="utf8", capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, code, proc.stderr)
        if code:
            self.assertFalse(proc.stdout)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        return proc.stdout if args[0] in ("flow", "html") else json.loads(proc.stdout)

    def files(self):
        return {p.relative_to(self.root):(p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*") if p.is_file()}

    def test_readonly_pipeline(self):
        (self.root / "流程 表.md").write_text(TABLE, "utf-8-sig")
        before = self.files()
        model = self.cli("model", "流程 表.md")
        plan = self.cli("paths", "-", data=model)
        self.assertEqual(plan["model"], model)
        self.assertEqual(plan["summary"]["covered_edges"], 6)
        self.assertFalse(plan["summary"]["executed"])
        compact = self.cli("paths", "流程 表.md", "--compact")
        self.assertNotIn("model", compact)
        self.assertEqual(compact["paths"][0]["edges"], ["A","C","D","A","B"])
        self.assertEqual(compact["paths"][0]["assumptions"], {"有权":True})
        selected = self.cli("impact", "-", "共享校验", data=model)
        self.assertEqual(selected["affected_modules"], ["共享校验", "解析器", "导入页"])
        self.assertEqual([p["edges"] for p in selected["affected_paths"]],
                         [["A","C","D","A","B"], ["A","C","E"]])
        self.assertFalse(selected["gaps"])
        self.assertIn("已核验", self.cli("flow", "calibrated", "-", data=model))
        self.assertIn("更换文件重试", self.cli("html", "calibrated", "流程 表.md"))
        self.assertIn("提交", self.cli("flow", "calibrated", "-", data=OLD))
        self.assertEqual(self.cli("patterns", "calibrated")["suggestions"], [])
        self.assertEqual(before, self.files())

    def test_budget_and_invalid_arguments(self):
        few = self.cli("paths", "-", "--max-paths", "1", "--max-steps", "2", data=TABLE)
        self.assertTrue(few["uncovered"])
        self.assertIn("max_steps", few["stopped"])
        for args in [("model", "-", "--compact"), ("paths", "-", "--state", "open"),
                     ("paths", "-", "--time-ms", "0"), ("impact", "-"), ("patterns", "calibrated", "-"),
                     ("model", "-", "extra"), ("paths", "-", "--max-steps", "129")]:
            self.cli(*args, data=TABLE, code=2)

    def test_scope_checked_before_reading(self):
        self.cli("paths", "../秘密.md", code=2)
        self.cli("patterns", "../others", code=2)
        (self.root / ".structured-review.json").write_text(
            '{"version":1,"exclude":["Private","reviews/calibrated"]}', "utf8")
        before = self.files()
        for args in [("paths","private/1.md"), ("model","Private/2.json"), ("impact","PRIVATE/a","A"),
                     ("flow","calibrated","private/a"), ("patterns","calibrated"), ("show","calibrated"),
                     ("record","calibrated","-"), ("html","calibrated"), ("retrospective","calibrated")]:
            self.assertIn(".structured-review.json exclude", self.cli(*args, code=2))
        self.assertEqual(before, self.files())

    def test_impact_reserves_budget_for_change(self):
        plan = self.cli("impact", "-", "帮助", "--max-paths", "1", data=TABLE)
        self.assertEqual([p["edges"] for p in plan["affected_paths"]], [["F"]])
        self.assertFalse(plan["uncovered"])
        self.assertFalse(plan["stopped"])
        prefix = self.cli("impact", "-", "共享校验", "--max-steps", "1", data=TABLE)
        self.assertFalse(prefix["affected_paths"][0]["terminal"])
        self.assertTrue(prefix["gaps"])

    def test_reject_modified_ledger(self):
        item = json.loads(self.first.read_text("utf8"))
        item["verdict"] = "通过"
        self.first.write_text(json.dumps(item), "utf8")
        self.assertIn("台账内容已变", self.cli("patterns", "calibrated", code=2))

    def test_legacy_append_preserves_identity(self):
        prev = json.loads(self.first.read_text("utf8"))
        self.assertEqual(self.cli("show", "calibrated"), prev)
        self.assertEqual(self.cli("scan", "calibrated")["changes"], [])
        (self.root / "prototype.html").write_text("本页错误分支增加重试，可重新提交。", "utf8")
        before = self.files()
        token = self.cli("scan", "calibrated")["token"]
        req = dict(prev["request"], phase="regression", revision=1, token=token, findings=[], events=[
            dict(id="F-001", action="fixed", evidence="新增重试入口"),
            dict(id="F-001", action="verified", evidence="独立核对第1行，本页失败后可重新提交")])
        req["checks"][0].update(result="pass", evidence="原型第1行保留原页重试")
        preview = self.cli("preview", "calibrated", "-", data=req)
        self.assertEqual(before, self.files())
        saved = self.cli("record", "calibrated", "-", data=req)
        self.assertEqual(preview["issues"], saved["issues"])
        self.assertEqual(self.cli("show", "calibrated"), saved)
        self.assertEqual(saved["project_rules"], prev["project_rules"])
        self.assertEqual(saved["issues"][0]["severity_basis"], prev["issues"][0]["severity_basis"])
        self.assertEqual((saved["revision"], saved["issues"][0]["state"], saved["verdict"]), (2,"closed","通过"))
        after = self.files()
        self.assertEqual(set(after)-set(before), {Path("reviews/calibrated/R000002.json")})
        self.assertEqual(before, {k:after[k] for k in before})
