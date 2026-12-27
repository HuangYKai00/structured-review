"""读取 V2.1.0 原生历史，在隔离副本核对 CLI 输出和跨版续写。"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from review import read_history
from snapshot import digest

PROJECT = ROOT / "tests/fixtures/v2.1.0/project"
CASE = "deferred"
FOLDER = Path("reviews") / CASE


def inventory(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class Frozen211(unittest.TestCase):
    def setUp(self):
        old = inventory(PROJECT)
        self.addCleanup(lambda: self.assertEqual(inventory(PROJECT), old))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "续写 副本"
        shutil.copytree(PROJECT, self.root)

    def cli(self, action, *args, data=None):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "review.py"), action, CASE, *args],
            input=json.dumps(data, ensure_ascii=False) if data is not None else None,
            cwd=self.root, encoding="utf8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_old_nonblocking_defer_keeps_original_verdict(self):
        history = []
        last = read_history(PROJECT, PROJECT / FOLDER, history, for_append=True)
        self.assertEqual([r["verdict"] for r in history], ["不通过", "不通过"])
        self.assertEqual([r["issues"][0]["state"] for r in history], ["open", "deferred"])
        item = last["issues"][0]
        self.assertEqual((item["id"], item["level"], item["blocking"]), ("F-001", "P2", False))
        self.assertNotIn("severity_basis", item)
        self.assertTrue(last["checks"][0]["required"])
        self.assertEqual(last["checks"][0]["result"], "fail")
        self.assertEqual(item["check_ids"], [last["checks"][0]["id"]])

    def test_eight_original_cli_outputs_read_only(self):
        before = inventory(self.root)
        baseline = json.loads((ROOT / "tests/v211eval/baseline.json").read_bytes())
        self.assertEqual(baseline["source_version"], "2.1.0")
        outputs = baseline["ledger"][CASE]
        self.assertEqual(set(outputs), {"show", "summary", "report", "report --blocking",
                                        "patterns", "retrospective", "scan", "issue"})
        for label, (_, expected) in outputs.items():
            with self.subTest(label=label):
                command, *args = label.split()
                text = self.cli(command, *(["F-001"] if command == "issue" else args))
                self.assertEqual(sha256(text.encode()).hexdigest(), expected)
        self.assertEqual(inventory(self.root), before)

    def test_preview_append_and_reopen_history_without_migration(self):
        latest = json.loads(self.cli("show"))
        old = latest["issues"][0]
        (self.root / "prototype.html").write_bytes(
            '<main id="error"><button>重试</button><a href="/">回首页</a></main>\n'.encode())
        scan = json.loads(self.cli("scan"))
        self.assertEqual(scan["changes"], ["prototype.html"])
        check = dict(latest["checks"][0], result="pass", evidence="修改后错误页已提供原页重试按钮")
        events = [
            dict(id="F-001", action="fixed", evidence="错误分支补回按钮，保留回首页链接"),
            dict(id="F-001", action="verified", evidence="静态复核新版 #error 内包含重试按钮和返回链接"),
        ]
        req = dict(latest["request"], phase="regression", revision=2, token=scan["token"],
                   checks=[check], findings=[], events=events)
        before = inventory(self.root)
        preview = json.loads(self.cli("preview", "-", data=req))
        self.assertEqual(inventory(self.root), before)
        saved = json.loads(self.cli("record", "-", data=req))
        self.assertEqual(saved["issues"], preview["issues"])
        self.assertEqual(saved["previous"], digest(latest))
        self.assertEqual((saved["revision"], saved["verdict"]), (3, "通过"))
        current, = saved["issues"]
        self.assertEqual(current["state"], "closed")
        for key in ("first", "id", "fingerprint", "level", "grade", "blocking", "check_ids"):
            self.assertEqual(current[key], old[key], key)
        self.assertEqual(current["history"][:-2], old["history"])
        self.assertEqual(current["history"][-2:], [dict(e, attempt=1, round=3) for e in events])
        self.assertEqual(read_history(self.root, self.root / FOLDER, for_append=True), saved)
        after = inventory(self.root)
        self.assertEqual(json.loads(after.pop(FOLDER / "R000003.json")[0]), saved)
        self.assertEqual(after, before)
