"""V1.1 定级、旧版降级和端到端命令回归。只写临时副本。"""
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
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))
from snapshot import digest
from severity import classify
from retrospective import missing_fields, retrospective
from ledger import advance
from score_eval import parse, score
from build_eval import read, read_paths


def facts(impact, **options):
    return dict(impact=impact, grade="E2", evidence="已核实的模拟证据", required_failed=True) | options


class Calibration(unittest.TestCase):
    def test_reduced_stop_and_risk_links(self):
        path = ROOT / "tests/fixtures/v1.0/reviews/stopped/R000001.json"
        old = json.loads(path.read_text("utf8"))
        self.assertEqual(missing_fields(old, True), [])
        for invalid in (None, [], False, ""):
            self.assertIn("stop", missing_fields(dict(old, stop=invalid), True))
        mixed = json.loads((ROOT / "tests/fixtures/v1.0.1/reviews/mixed/R000002.json").read_text("utf8"))
        self.assertEqual(missing_fields(mixed, True), [])
        mixed["issues"][1].pop("check_ids")
        self.assertIn("issues[1].history/check_ids", missing_fields(mixed, True))

    def test_grade_and_blocking_are_independent(self):
        for impact, level in [("outage", "P0"), ("loss", "P0"), ("core", "P1"),
                              ("local", "P2"), ("minor", "P3")]:
            for failed in (True, False):
                item = facts(impact, required_failed=failed)
                if impact == "core":
                    item["alternative"] = "none"
                if impact == "loss":
                    item["recovery"] = "impossible"
                result = classify(item)
                self.assertEqual((result["level"], result["blocking"]),
                                 (level, failed or level in ("P0", "P1")))
                self.assertEqual(result, classify(deepcopy(item)))

    def test_uncertain_scope(self):
        unknown = facts("unknown", grade="E1", required_failed=False)
        self.assertEqual(classify(unknown)["level"], "R")
        for invalid in [facts("loss"), facts("loss", recovery="unknown"),
                        facts("loss", recovery="available"), facts("core", alternative="available"),
                        facts("local", grade="E1"), facts("minor", required_failed="false"),
                        facts("unknown", grade="E1"), facts("outage", evidence=" "),
                        dict(unknown, grant=True)]:
            with self.assertRaises(ValueError):
                classify(invalid)

    def test_frozen_evaluation(self):
        docs = read("v1.1")
        self.assertLessEqual(set(read_paths()), set(docs))
        frozen = (ROOT / "tests/evaluation/v1.1.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(frozen.encode()).hexdigest(),
                         "abeb70496e7cdca48661168a2884654b03b18c00fc93ee3e4dae9acb84b7f7be")
        cases = read("cases")
        self.assertEqual(len(cases), 40)
        self.assertEqual({x["id"] for x in cases}, set(read("gold")))
        self.assertEqual([sum(c["category"] == k for c in cases) for k in
                          "需求 流程 原型 规划 实现 复审 去重 验收 边界".split()], [4,6,4,4,5,5,4,4,4])

    def test_scoring_denominators_and_wrong_match(self):
        gold = {"01": read("gold")["01"]}
        empty = parse("01|Y|-|-|-|未知")
        out = score(gold, empty, {"01": []}, {"01": "需求"})
        self.assertEqual(out["rates"]["miss"], 1)
        self.assertIsNone(out["rates"]["false_share"])
        wrong = parse("01|Y|P2,1,首轮,E2,另一个错误|-|-|依据")
        out = score(gold, wrong, {"01": [None]}, {"01": "需求"})
        self.assertEqual((out["rates"]["miss"], out["rates"]["false_share"]), (1, 1))
        self.assertIsNone(out["rates"]["severe_recall"])
        self.assertIsNone(out["rates"]["duplicate_recall"])
        self.assertIsNone(score({"01":{"roots":[]}},empty,{"01":[]},{"01":"流程"})["rates"]["miss"])


class V103Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="第三阶段 台账 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "tests/fixtures/v1.0.3", self.root, dirs_exist_ok=True)
        self.folder = self.root / "reviews/archive"
        self.path = self.folder / "R000002.json"
        self.prev = json.loads(self.path.read_text("utf8"))

    def cli(self, *args, data=None, code=0):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", SKILL / "scripts/review.py", *args],
                           cwd=self.root, input=json.dumps(data), encoding="utf8", capture_output=True)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertFalse(p.stdout)
            return p.stderr
        return p.stdout if args[0] in ("flow", "html", "report") else json.loads(p.stdout)

    def files(self):
        return {p.name:(p.read_bytes(), p.stat().st_mtime_ns) for p in self.folder.iterdir()}

    def save_sparse(self):
        self.prev.pop("checksum")
        self.prev["checksum"] = digest(self.prev)
        self.path.write_text(json.dumps(self.prev), "utf8")

    def acceptance(self):
        return dict(self.prev["request"], phase="acceptance", revision=2, findings=[], events=[])

    def test_reclassifications_in_one_round(self):
        row = json.loads((self.folder / "R000001.json").read_text("utf8"))
        req = row["request"]
        item = req["findings"][0]
        req["events"] = [dict(id="F-001", action="reclassify", evidence="更正", reason="复核",
                              finding=dict(item, level=level, grade=grade))
                         for level, grade in [("R", "E1"), ("P2", "E2")]]
        with self.assertRaisesRegex(ValueError,"新证据"):
            advance({},req,row["snapshot"])
        req["events"][0]["evidence"]="第一次复核仅见局部截图，核心阻断存疑"
        req["events"][1]["evidence"]="第二次核对完整页面，确认仅次要入口缺失"
        view = retrospective([advance({}, req, row["snapshot"])])
        self.assertEqual(view["first_defect_sources"], {"首轮":1})
        self.assertEqual([(e["before"], e["after"]) for e in view["rounds"][0]["level_changes"]],
                         [("P1", "R"), ("R", "P2")])

    def test_closed_history_never_reopens(self):
        before = self.files()
        self.assertEqual(self.cli("show", "archive"), self.prev)
        self.assertEqual(self.cli("scan", "archive")["changes"], [])
        preview = self.cli("preview", "archive", "-", data=self.acceptance())
        self.assertEqual(self.files(), before)
        saved = self.cli("record", "archive", "-", data=self.acceptance())
        self.assertEqual(preview["issues"], self.prev["issues"])
        self.assertEqual(saved["issues"], self.prev["issues"])
        self.assertEqual((saved["revision"], saved["verdict"], saved["stop"]), (3, "通过", ["验收结束"]))
        self.assertEqual(saved, self.cli("show", "archive"))
        for key, value in before.items():
            self.assertEqual(self.files()[key], value)

    def test_sparse_metrics_do_not_change_judgment(self):
        for field in ("counts", "stats", "request"):
            self.prev.pop(field)
        self.save_sparse()
        before = self.files()
        self.assertEqual(self.cli("show", "archive"), self.prev)
        summary = self.cli("summary", "archive")
        self.assertEqual(summary["verdict"], "通过")
        self.assertIn("stats", summary["unavailable"])
        self.assertEqual(summary["identities"][0]["id"], "F-001")
        self.assertIn("缺少字段", self.cli("report", "archive"))
        self.assertIsNone(self.cli("retrospective", "archive")["recurrences"])
        self.assertEqual(before, self.files())
        req = json.loads((ROOT / "tests/fixtures/v1.0.3/reviews/archive/R000002.json").read_text("utf8"))["request"]
        out = self.cli("record", "archive", "-", data=dict(req, phase="acceptance", revision=2, events=[]))
        self.assertEqual(out["verdict"], "通过")
        self.assertEqual(self.files()[self.path.name], before[self.path.name])

    def test_missing_stop_prevents_append(self):
        self.prev.pop("stop")
        self.save_sparse()
        before = self.files()
        self.assertIn("stop", self.cli("pending", "archive")["unavailable"])
        error = self.cli("record", "archive", "-", data=self.acceptance(), code=2)
        self.assertIn("仅可读取", error)
        self.assertEqual(self.files(), before)

    def test_views_are_read_only(self):
        before = self.files()
        self.assertEqual(self.cli("grade", "-", data=facts("minor"))["level"], "P3")
        model = dict(start="A", states=["A","B"], edges=[])
        self.assertIn("不可达", self.cli("flow", "archive", "-", data=model))
        self.assertIn("AC1", self.cli("flow", "archive"))
        self.assertIn("F-001", self.cli("html", "archive", "-", data=model))
        view = self.cli("retrospective", "archive")
        self.assertEqual([r["verdict"] for r in view["rounds"]], ["不通过", "通过"])
        self.assertEqual(view["first_defect_sources"], {"首轮":1})
        self.assertIsNone(view["miss_rate"])
        self.assertIsNone(view["false_positive_rate"])
        self.assertEqual(self.files(), before)

    def test_new_basis_survives_round_trip(self):
        req = json.loads((self.folder / "R000001.json").read_text("utf8"))["request"]
        req["token"] = self.cli("scan", "new", *req["paths"])["token"]
        item = req["findings"][0]
        item["severity_basis"] = facts("local")
        self.assertIn("定级依据", self.cli("record", "new", "-", data=req, code=2))
        self.assertFalse((self.root / "reviews/new").exists())
        item["level"] = "P2"
        saved = self.cli("record", "new", "-", data=req)
        self.assertEqual(saved["verdict"], "不通过")
        self.assertEqual(self.cli("show", "new")["issues"][0]["severity_basis"], facts("local"))
        self.assertIn("已核实的模拟证据", self.cli("report", "new"))
        self.assertIn("已核实的模拟证据", self.cli("html", "new"))

    def test_views_refuse_tampered_ancestor(self):
        first = self.folder / "R000001.json"
        row = json.loads(first.read_text("utf8"))
        row["verdict"] = "通过"
        first.write_text(json.dumps(row), "utf8")
        for name in ("flow", "retrospective", "html"):
            self.assertIn("台账内容已变", self.cli(name, "archive", code=2))
