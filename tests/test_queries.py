"""跨版本真实 CLI 回归。仅在临时副本中操作。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

FIXTURES = Path(__file__).parent / "fixtures"
ENTRY = FIXTURES.parents[1] / "structured-review/scripts/review.py"


class QueryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="台账 查询 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(FIXTURES / "v1.0.1", self.root, dirs_exist_ok=True)

    def run_cli(self, action, *args, case="mixed", data=None, code=0):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(ENTRY), action, case, *args],
            cwd=self.root, encoding="utf8", capture_output=True,
            input=json.dumps(data, ensure_ascii=False) if data is not None else "",
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertFalse(result.stdout)
            return result.stderr
        return result.stdout if action == "report" else json.loads(result.stdout)

    def files(self):
        return {p.relative_to(self.root): (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.root.rglob("*") if p.is_file()}

    def test_all_queries_read_only_and_consistent(self):
        before = self.files()
        full = self.run_cli("show")
        self.assertEqual(full, json.loads(before[Path("reviews/mixed/R000002.json")][1]))
        summary = self.run_cli("summary")
        self.assertEqual(summary["blocking_issues"], ["F-001"])
        self.assertEqual(summary["pending_checks"], ["AC1", "AC2"])
        self.assertEqual(summary["pending_issues"], ["F-001", "F-002"])
        for key in ("counts", "stats", "missing_input", "stop", "basis", "scope"):
            self.assertEqual(summary[key], full[key])
        for key in ("request", "snapshot", "issues", "checks"):
            self.assertNotIn(key, summary)
        pending = self.run_cli("pending")
        self.assertEqual(pending["checks"], full["checks"])
        self.assertEqual([i["id"] for i in pending["issues"]], ["F-001", "F-002"])
        self.assertEqual([i["effect"] for i in pending["issues"]], ["blocking", "pending"])
        changes = self.run_cli("changes")
        self.assertEqual(changes["changes"], ["prototype.html"])
        self.assertEqual(changes["issue_ids"], ["F-001", "F-003"])
        self.assertFalse(changes["baseline"])
        issues = self.run_cli("issues")
        self.assertEqual(issues["matched"], 3)
        self.assertNotIn("history", issues["issues"][0])
        single = self.run_cli("issue", "F-003")
        self.assertEqual(single["issue"], full["issues"][2])
        self.assertEqual(single["issue"]["history"][-1]["decision"], "不在需求内")
        for data in (summary, pending, changes, issues, single):
            for key in ("verdict", "revision", "stop", "phase"):
                self.assertEqual(data[key], full[key])
        self.assertEqual(before, self.files())

    def test_combined_filters(self):
        result = self.run_cli("issues", "--level", "P1", "--state", "verifying",
                              "--source", "首轮", "--check", "AC1")
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["issues"][0]["id"], "F-001")
        self.assertEqual(self.run_cli("issues", "--check", "AC2")["issues"][0]["id"], "F-002")
        self.assertEqual(self.run_cli("issues", "--level", "P1", "--state", "open")["issues"], [])

    def test_invalid_queries_do_not_create_ledger(self):
        before = self.files()
        for action, args in (("issue", []), ("issue", ["F-999"]), ("issue", ["F-001", "F-002"]),
                             ("changes", ["extra"]), ("summary", ["--state", "open"]),
                             ("issues", ["--level", "P9"]), ("record", ["-", "--state", "open"])):
            with self.subTest(action=action, args=args):
                self.run_cli(action, *args, code=2)
        self.run_cli("summary", case="未知", code=2)
        self.run_cli("issues", case="../外部", code=2)
        self.assertFalse((self.root / "reviews/未知").exists())
        self.assertEqual(before, self.files())

    def test_queries_reject_broken_history(self):
        # 只损坏测试副本的首轮，末轮保持有效，防止查询绕过历史链校验。
        first = self.root / "reviews/mixed/R000001.json"
        data = json.loads(first.read_text("utf8"))
        data["scope"] = "已改变"
        first.write_text(json.dumps(data), encoding="utf8")
        for action in ("summary", "pending", "issue", "issues", "changes"):
            args = ["F-001"] if action == "issue" else []
            self.assertIn("台账内容已变", self.run_cli(action, *args, code=2))

    def test_recorded_changes_are_distinct_from_scan(self):
        recorded = self.run_cli("changes")
        (self.root / "spec.md").write_text("新内容", encoding="utf8")
        self.assertEqual(self.run_cli("scan")["changes"], ["spec.md"])
        self.assertEqual(self.run_cli("changes"), recorded)

    def test_v101_append_across_releases(self):
        before = self.files()
        old = self.run_cli("show")
        req = dict(old["request"], phase="regression", revision=old["revision"],
                   events=[dict(action="verified", id="F-001", attempt=1, evidence="修复后重新触发成功")])
        req["checks"][0].update(result="pass", evidence="当前原型含重试按钮", observed="static")
        preview = self.run_cli("preview", "-", data=req)
        self.assertEqual(preview["verdict"], "待验证")
        self.assertEqual(before, self.files())
        self.run_cli("record", "-", data=req)
        self.assertEqual(self.run_cli("pending")["checks"], [old["checks"][1]])
        req.update(phase="acceptance", revision=3,
                   events=[dict(action="reject", id="F-002", decision="样本验证已排除风险", evidence="焦点回放")])
        req["checks"][1].update(result="pass", observed="foreground", environment="合成版 3", evidence="模拟测试数据，焦点回到输入框")
        self.run_cli("record", "-", data=req)
        new = self.run_cli("show")
        self.assertEqual((new["revision"], new["verdict"], new["stop"]), (4, "通过", ["验收结束"]))
        self.assertEqual(self.run_cli("pending")["issues"], [])
        self.assertEqual(self.run_cli("pending")["checks"], [])
        self.assertEqual(self.run_cli("summary")["blocking_issues"], [])
        self.assertEqual([i["state"] for i in new["issues"]], ["closed", "rejected", "rejected"])
        self.assertIn("不在需求内", self.run_cli("report"))
        for prior, current in zip(old["issues"], new["issues"]):
            self.assertEqual(prior["id"], current["id"])
            self.assertEqual(prior["history"], current["history"][:len(prior["history"])])
        after = self.files()
        for key, val in before.items():
            self.assertEqual(after[key], val)

    def test_v102_replay_and_append(self):
        shutil.copytree(FIXTURES / "v1.0.2", self.root, dirs_exist_ok=True)
        original = self.files()
        old = self.run_cli("show", case="retry")
        key = Path("reviews/retry/R000001.json")
        self.assertEqual(old, json.loads(original[key][1]))
        self.assertEqual(old["verdict"], "不通过")
        self.assertEqual(self.run_cli("summary", case="retry")["blocking_issues"], ["F-001"])
        self.assertEqual(self.files(), original)
        (self.root / "prototype.html").write_text("失败页可原页重试，重试成功进入列表", "utf8")
        scan = self.run_cli("scan", case="retry")
        self.assertEqual(scan["changes"], ["prototype.html"])
        req = dict(old["request"], revision=1, phase="regression", token=scan["token"], findings=[],
                   events=[dict(action="fixed", id="F-001", evidence="修改失败页"),
                           dict(action="verified", id="F-001", evidence="原型第1行明确原页可重试并进入列表")])
        req["checks"][0].update(result="pass", evidence="第1行存在原页重试出口")
        before = self.files()
        self.assertEqual(self.run_cli("preview", "-", case="retry", data=req)["verdict"], "通过")
        self.assertEqual(self.files(), before)
        new = self.run_cli("record", "-", case="retry", data=req)
        self.assertEqual(new, self.run_cli("show", case="retry"))
        self.assertEqual((new["revision"], new["verdict"]), (2, "通过"))
        self.assertEqual([(i["id"], i["state"]) for i in new["issues"]], [("F-001", "closed")])
        self.assertEqual(new["issues"][0]["history"][:1], old["issues"][0]["history"])
        self.assertEqual(self.files()[key], original[key])

    def test_v10_does_not_need_new_fields(self):
        shutil.copytree(FIXTURES / "v1.0", self.root, dirs_exist_ok=True)
        before = self.files()
        result = self.run_cli("summary", case="stopped")
        self.assertEqual(result["stop"], ["用户限定首轮"])
        self.assertEqual(result["failed_checks"], ["AC1"])
        self.assertEqual(self.run_cli("pending", case="stopped")["checks"][0]["result"], "fail")
        self.assertTrue(self.run_cli("changes", case="stopped")["baseline"])
        self.assertEqual(self.run_cli("summary", case="legacy")["blocking_issues"], ["F-001"])
        item = self.run_cli("issue", "F-001", case="legacy")["issue"]
        self.assertNotIn("attempt", item["history"][-1])
        self.assertEqual(self.files(), before)
