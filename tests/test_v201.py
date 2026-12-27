"""V2.0.1 输入边界、可追溯证据与冻结版本的命令行验收。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
sys.path.insert(0, str(ROOT / "tools"))
import eval_v201 as evaluation
from ledger import advance
from review import read_history, run
from report import render
from severity import classify
from snapshot import digest, parse_input
from validate import validate_finding

OLD = ROOT / "tests/fixtures/v2.0"
FOLDER = Path("reviews/restored")
PROOF = dict(origin="provided", environment="测试版甲", steps="选择损坏文件导入", result="错误页只显示关闭按钮")


def frozen(n):
    return json.loads((OLD / FOLDER / f"R{n:06d}.json").read_text("utf8"))


def files(root):
    return {p.relative_to(root):(p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class Evidence201(unittest.TestCase):
    def test_baseline_chain_and_hashes(self):
        base = json.loads((ROOT / "tools/context-v2.0.json").read_text("utf8"))["records"]
        groups = sorted(p for p in (ROOT/"tests/fixtures").glob("v*/reviews/*")
                        if p.parent.parent.name not in {"v2.0.1", "v2.0.2", "v2.0.3"})
        self.assertEqual({folder.name for folder in groups}, set(base) - {"large"})
        rounds = 0
        for folder in groups:
            history = []
            root = folder.parent.parent.resolve()
            before = files(root)
            row = read_history(root, folder.resolve(), history, for_append=True)
            rounds += len(history)
            for key, text in (("sha256", json.dumps(row, ensure_ascii=False, indent=2)),
                              ("report_sha256", render(row))):
                self.assertEqual(hashlib.sha256((text+"\n").encode()).hexdigest(), base[folder.name][key])
            self.assertEqual(before,files(root))
        self.assertEqual(rounds,11)

    def test_frozen_resources_and_evidence_labels(self):
        docs = evaluation.read("v2.0.1")
        self.assertEqual(set(docs),set(evaluation.old.read("v2.0")))
        frozen_docs = (evaluation.DATA / "v2.0.1.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(frozen_docs.encode()).hexdigest(),
                         "ed6019898e23c350845f3e27a8f87504f3ba11b68919b9cf674edf2c42ab790b")
        labels = (evaluation.DATA / "grades.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(labels.encode()).hexdigest(),
                         "f66c63febc2d598e8f91c40a8a0b5a0d5c391133f8ff118a43acd6820aee1352")

    def test_grades_distinct_from_severity(self):
        rows = evaluation.parse("01|Y|P2,1,首轮,E3,本轮实测原型缺少入口|-|-|待复核")
        out = evaluation.evidence(rows, {"01":[0]}, {"01":["E2"]})
        self.assertEqual(out["grade_accuracy"],0)
        self.assertEqual(out["grade_errors"],[["01.1","E2","E3"]])
        self.assertEqual(out["e3_source_prefix"]["01.1"],"本轮实测")
        self.assertIsNone(evaluation.evidence(rows, {"01":[None]}, {"01":[]})["grade_accuracy"])

    def test_replay_evidence_and_scores(self):
        scores = evaluation.read("scores")
        for arm in evaluation.BASE:
            current = evaluation.evaluate(arm, lambda _: [])
            for row in scores[arm]["runs"]:
                self.assertGreater(min(row["input_tokens"], row["output_tokens"]), 0)
                row.update(input_tokens=0, output_tokens=0)
            self.assertEqual(current, scores[arm])
            if arm in "lm":
                self.assertEqual(current["grade_drift"], {})
                for row in current["runs"]:
                    self.assertFalse(row["grade_errors"] or row["deviations"])
                    self.assertEqual(list(row["e3_source_prefix"].values()),
                                     ["所给记录"] * (2 if arm == "l" else 0))

    def test_duplicate_and_non_json(self):
        for data in ('{"a":0,"a":1}', r'{"list":[{"x":false,"\u0078":true}]}',
                     '{"grade":"E2","grade":"E3"}', '[NaN]', '[Infinity]'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_input(data)
        self.assertEqual(parse_input('\ufeff[{"a":0},{"a":1}]'), [{"a":0},{"a":1}])

    def test_proof_origin_and_completeness(self):
        base = frozen(1)["request"]["findings"][0]
        item = dict(base, grade="E3", severity_basis=dict(base["severity_basis"], grade="E3"))
        for invalid in [None, {}, dict(PROOF, origin="generated"), dict(PROOF, steps=" "),
                        dict(PROOF, result=0), dict(PROOF, environment=[]), dict(PROOF, extra=1)]:
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "E3"):
                    validate_finding(dict(item, reproduction=invalid))
                with self.assertRaisesRegex(ValueError, "E3"):
                    classify(dict(item["severity_basis"], reproduction=invalid))
        with self.assertRaisesRegex(ValueError, "E3"):
            validate_finding(item)
        with self.assertRaisesRegex(ValueError, "E3"):
            validate_finding(dict(base, reproduction=PROOF))
        for origin in ("provided", "executed"):
            valid = dict(PROOF, origin=origin)
            self.assertEqual(validate_finding(dict(item, reproduction=valid)), validate_finding(base))
            facts = dict(item["severity_basis"], reproduction=valid)
            self.assertEqual(classify(facts)["level"], "P2")
        with self.assertRaisesRegex(ValueError, "不一致"):
            validate_finding(dict(item, reproduction=PROOF, severity_basis=facts))

    def test_reclassification_also_requires_current_proof(self):
        first = frozen(1)
        old = first["request"]["findings"][0]
        change = dict(old, grade="E3", severity_basis=dict(old["severity_basis"], grade="E3"))
        event = dict(id="F-001", action="reclassify", evidence="提供运行日志", reason="本版复现", finding=change)
        req = dict(first["request"], phase="supplement", revision=1, findings=[], events=[event])
        with self.assertRaisesRegex(ValueError, "E3"):
            advance(first, req, first["snapshot"])
        change["reproduction"] = PROOF
        out = advance(first, req, first["snapshot"])
        self.assertEqual(out["issues"][0]["grade"], "E3")
        self.assertEqual(out["issues"][0]["reproduction"], PROOF)
        self.assertEqual(first, frozen(1))

    def test_previous_e3_result_is_not_new_evidence(self):
        first = frozen(1)
        req = first["request"]
        item = req["findings"][0]
        item["grade"] = item["severity_basis"]["grade"] = "E3"
        item["reproduction"] = PROOF
        req["events"] = frozen(2)["request"]["events"]
        closed = advance({},req,first["snapshot"])
        event = dict(id="F-001",action="reopen",reason="再查",evidence=PROOF["result"]+"  ")
        with self.assertRaisesRegex(ValueError,"新证据"):
            advance(closed,dict(req,revision=1,phase="regression",findings=[],events=[event]),first["snapshot"])


class Ledger201(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "旧 台账"
        shutil.copytree(OLD, self.root)

    def cli(self, *args, data="", error=False):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", SKILL / "scripts/review.py", *args],
                           cwd=self.root, encoding="utf8", capture_output=True, timeout=15,
                           input=data if isinstance(data, str) else json.dumps(data))
        self.assertEqual(p.returncode, 2 if error else 0, (args, p.stderr))
        if error:
            self.assertNotIn("Traceback", p.stderr)
            self.assertEqual(p.stdout, "")
            return p.stderr
        return p.stdout if args[0] in ("report","html","flow") else json.loads(p.stdout)

    def first_request(self):
        req = frozen(1)["request"]
        req["token"] = self.cli("scan", "fresh", *req["paths"])["token"]
        return req

    def acceptance(self):
        return dict(frozen(2)["request"], phase="acceptance", revision=2, findings=[], events=[])

    def replace_copy(self, n, row):
        # 仅在临时目录构造结构稀疏但校验链完好的旧格式样本。
        row.pop("checksum")
        row["checksum"] = digest(row)
        (self.root / FOLDER / f"R{n:06d}.json").write_text(json.dumps(row), "utf8")

    def test_rejected_input_cannot_create_or_append(self):
        raw = json.dumps(self.first_request(), separators=(",", ":"))
        first = raw.replace('"first_only":false', '"first_only":true,"first_only":false')
        check = raw.replace('"result":"fail"', '"result":"fail","result":"pass"')
        self.assertNotEqual(raw, first)
        self.assertNotEqual(raw, check)
        (self.root / "检查.json").write_text(check, "utf-8-sig")
        before = files(self.root)
        for args, data in [
                (("preview","fresh","-"), first), (("record","fresh","检查.json"), ""),
                (("record","restored","-"), '{"events":[{"id":"F-001","id":"F-002"}]}'),
                (("grade","-"), '{"grade":"E2","grade":"E3"}'),
                (("model","-"), '{"edges":[{"guard":true,"guard":false}]}'),
                (("rules","-"), first), (("paths","-"), '{"start":"A","start":"B"}'),
                (("flow","restored","-"), '{"start":"A","start":"B"}')]:
            with self.subTest(args=args):
                self.assertIn("重复字段", self.cli(*args, data=data, error=True))
        self.assertEqual(before, files(self.root))
        self.assertFalse((self.root / "reviews/fresh").exists())

    def test_proof_roundtrip_including_original_report(self):
        req = self.first_request()
        item = req["findings"][0]
        item["grade"] = item["severity_basis"]["grade"] = "E3"
        for action in ("record", "preview"):
            self.assertIn("E3", self.cli(action,"fresh","-",data=req,error=True))
        self.assertFalse((self.root / "reviews/fresh").exists())
        item["reproduction"] = PROOF
        preview = self.cli("preview","fresh","-",data=req)
        stored = self.cli("record","fresh","-",data=req)
        self.assertEqual(preview["issues"], stored["issues"])
        self.assertEqual(stored, self.cli("show","fresh"))
        self.assertEqual(self.cli("issue","fresh","F-001")["issue"]["reproduction"], PROOF)
        for command in ("report", "html"):
            self.assertIn(PROOF["steps"], self.cli(command, "fresh"))

    def test_same_level_retest_has_its_own_proof(self):
        req = self.first_request()
        before = self.cli("record","fresh","-",data=req)
        req.update(phase="supplement", revision=1)
        extra = req["findings"][0]
        extra["grade"] = extra["severity_basis"]["grade"] = "E3"
        extra.update(reproduction=PROOF, evidence="重复观察的实测日志")
        later = self.cli("record","fresh","-",data=req)
        self.assertEqual(later["issues"][0]["grade"], before["issues"][0]["grade"])
        self.assertEqual(later["issues"][0]["history"][-1]["observation"],extra)
        report = self.cli("report","fresh")
        self.assertIn("第 2 次 · E3 实测记录",report)
        self.assertIn(PROOF["environment"],report)

    def test_invalid_candidate_rejected_before_save(self):
        from argparse import Namespace
        req = self.first_request()
        invalid = deepcopy(frozen(1))
        invalid["issues"][0]["history"][0]["observation"] = None
        before = files(self.root)
        with patch("review.request_data", return_value=req), patch("review.advance", return_value=invalid):
            for action in ("preview","record"):
                args = Namespace(action=action, case="fresh", inputs=["-"])
                with self.assertRaisesRegex(ValueError, "候选记录"):
                    run(self.root, args)
        self.assertFalse((self.root / "reviews/fresh").exists())
        self.assertEqual(before, files(self.root))

    def test_v20_append_unchanged_closed_identity(self):
        before = files(self.root)
        req = self.acceptance()
        preview = self.cli("preview","restored","-",data=req)
        self.assertEqual(before, files(self.root))
        saved = self.cli("record","restored","-",data=req)
        self.assertEqual(saved["previous"], digest(frozen(2)))
        self.assertEqual(saved["issues"], frozen(2)["issues"])
        self.assertEqual(saved["issues"], preview["issues"])
        self.assertEqual((saved["revision"],saved["verdict"],saved["stop"]), (3,"通过",["验收结束"]))
        self.assertEqual(saved, self.cli("show","restored"))
        after = files(self.root)
        self.assertEqual(set(after)-set(before), {FOLDER / "R000003.json"})
        self.assertEqual(before, {k:after[k] for k in before})

    def test_v20_legacy_e3_not_regraded_or_backfilled(self):
        first, last = frozen(1), frozen(2)
        for n,row in enumerate((first,last),1):
            issue = row["issues"][0]
            self.assertNotIn("reproduction", issue)
            for f in (issue,issue["history"][0]["observation"],*row["request"]["findings"]):
                f["grade"] = f["severity_basis"]["grade"] = "E3"
            if n == 2:
                row["previous"] = digest(first)
            self.replace_copy(n,row)
        before = files(self.root)
        self.assertEqual(self.cli("show","restored"),last)
        result = self.cli("record","restored","-",data=self.acceptance())
        self.assertEqual(result["issues"],last["issues"])
        self.assertEqual(before,{k:files(self.root)[k] for k in before})

    def test_deficient_copy_readable_without_false_zero(self):
        last = frozen(2)
        del last["issues"][0]["history"][-1]["action"]
        self.replace_copy(2,last)
        before = files(self.root)
        self.assertEqual(self.cli("show","restored"),last)
        self.assertEqual(self.cli("summary","restored")["verdict"],"通过")
        self.assertTrue(self.cli("issue","restored","F-001")["unavailable"])
        self.assertIn("保留原裁决", self.cli("report","restored"))
        for action in ("patterns","retrospective"):
            self.assertIsNone(self.cli(action,"restored")["recurrences"])
        for action in ("record","preview"):
            self.assertIn("仅可读取",self.cli(action,"restored","-",data=self.acceptance(),error=True))
        self.assertEqual(before,files(self.root))

    def test_legacy_event_metadata_retained_only_on_read(self):
        last = frozen(2)
        last["issues"][0]["history"][-1]["memo"] = "旧版附注"
        self.replace_copy(2, last)
        before = files(self.root)
        result = self.cli("record","restored","-",data=self.acceptance())
        self.assertEqual(result["issues"],last["issues"])
        self.assertEqual(before,{k:files(self.root)[k] for k in before})
        req = self.first_request()
        req["events"] = [dict(id="F-001",action="fixed",evidence="修复",memo="新注释")]
        self.assertIn("memo", self.cli("preview","fresh","-",data=req,error=True))

    def test_inconsistent_history_rejected_even_with_valid_checksum(self):
        last = frozen(2)
        last["issues"][0]["history"][0]["observation"]["title"] = "后轮修改旧观察"
        self.replace_copy(2,last)
        before = files(self.root)
        self.assertEqual(self.cli("show","restored"),last)
        self.assertIn("历史冲突",self.cli("summary","restored")["unavailable"][0])
        self.assertIn("历史冲突",self.cli("report","restored"))
        self.assertIn("F-001.history",self.cli("html","restored"))
        self.assertIn("历史冲突",self.cli("record","restored","-",data=self.acceptance(),error=True))
        self.assertEqual(before,files(self.root))

    def test_sparse_projection_does_not_discard_valid_neighbors(self):
        last = frozen(2)
        last["issues"].insert(0,None)
        last["checks"].append(None)
        self.replace_copy(2,last)
        before = files(self.root)
        self.assertTrue(self.cli("summary","restored")["unavailable"])
        self.assertEqual(self.cli("issue","restored","F-001")["issue"]["state"],"closed")
        self.assertIn("检查项缺失", self.cli("flow","restored"))
        self.assertIn("unavailable", self.cli("html","restored"))
        self.assertEqual(before,files(self.root))
