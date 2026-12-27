"""V2.1.2 合成撤回流程，保留静态与所给运行记录两轮证据，只在隔离副本续写。"""
from argparse import Namespace
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_fixture211 import inventory

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from model import parse_model
from paths import generate_paths
from review import read_history, run
from snapshot import digest, snapshot

SOURCE = ROOT / "tests/fixtures/v2.1.2/project"
CASE = "cancelled"
FOLDER = Path("reviews") / CASE


def submit(root, action, request):
    args = Namespace(action=action, case=CASE, inputs=["-"])
    with patch("sys.stdin", StringIO(json.dumps(request, ensure_ascii=False))):
        return run(root, args)


class Cancelled213(unittest.TestCase):
    def setUp(self):
        before = inventory(SOURCE)
        self.addCleanup(lambda: self.assertEqual(before, inventory(SOURCE)))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "重试 跨版"
        shutil.copytree(SOURCE, self.root)

    def test_eight_original_commands(self):
        before = inventory(self.root)
        baseline = json.loads((ROOT / "tests/v213eval/baseline.json").read_bytes())
        self.assertEqual(baseline["version"], "2.1.2")
        outputs = baseline["ledger"][CASE]
        self.assertEqual(set(outputs), {"show", "summary", "report", "report --blocking",
                                        "patterns", "retrospective", "scan", "issue"})
        for label, (_, expected) in outputs.items():
            with self.subTest(label=label):
                command, *args = label.split()
                if command == "issue":
                    args = ["F-001"]
                out = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "review.py"),
                                      command, CASE, *args], cwd=self.root, capture_output=True,
                                     encoding="utf8", check=True)
                self.assertEqual(sha256(out.stdout.encode()).hexdigest(), expected)
        self.assertEqual(before, inventory(self.root))

    def test_append_preserves_both_evidence_sources(self):
        root = self.root
        history = []
        latest = read_history(root, root / FOLDER, history, for_append=True)
        self.assertEqual([row["verdict"] for row in history], ["不通过", "不通过"])
        issue, = latest["issues"]
        self.assertEqual((issue["id"], issue["grade"], issue["check_ids"]), ("F-001", "E2", ["AC1", "AC2"]))
        first, second = [item["observation"] for item in issue["history"]]
        self.assertEqual((first["grade"], second["grade"], second["reproduction"]["origin"]),
                         ("E2", "E3", "provided"))

        flow = root / "flow.md"
        source = flow.read_text("utf8")
        fixed = source.replace("已送达 | R1 | - |", "已送达 | R1 | 已撤回=false |")
        for text, expected in [(source, {"AC", "ABC", "ABD"}), (fixed, {"AC", "ABD"})]:
            result = generate_paths(parse_model(text))
            self.assertFalse(result["summary"]["executed"])
            self.assertEqual({"".join(p["edges"]) for p in result["paths"]}, expected)
        flow.write_bytes(fixed.encode())
        proof = "合成回放 Q8 撤回后仅丢弃，未撤回的 Q9 正常投递"
        (root / "trace.txt").write_bytes(("队列模拟版 2。" + proof).encode())
        checks = [dict(latest["checks"][0], result="pass", evidence="新版 C 仅允许未撤回的任务投递"),
                  dict(latest["checks"][1], result="pass", evidence=proof, environment="队列模拟版 2")]
        events = [dict(id="F-001", action="fixed", evidence="转换 C 补充撤回守卫"),
                  dict(id="F-001", action="verified", evidence=second["reproduction"]["result"])]
        req = dict(latest["request"], phase="regression", revision=2, findings=[], checks=checks,
                   token=snapshot(root, latest["snapshot"]["paths"])["token"], events=events)
        before = inventory(root)
        with self.assertRaisesRegex(ValueError, "独立验证"):
            submit(root, "record", req)
        self.assertEqual(before, inventory(root))
        events[1]["evidence"] = proof
        preview = submit(root, "preview", req)
        self.assertEqual(before, inventory(root))
        saved = submit(root, "record", req)
        self.assertEqual(saved["issues"], preview["issues"])
        self.assertEqual((saved["revision"], saved["previous"], saved["verdict"]), (3, digest(latest), "通过"))
        closed, = saved["issues"]
        self.assertEqual(closed["state"], "closed")
        self.assertEqual(closed["history"][:-2], issue["history"])
        for key in ("id", "fingerprint", "level", "grade", "check_ids", "first"):
            self.assertEqual(closed[key], issue[key])
        self.assertEqual(read_history(root, root / FOLDER, for_append=True), saved)
        after = inventory(root)
        self.assertEqual(json.loads(after.pop(FOLDER / "R000003.json")[0]), saved)
        self.assertEqual(before, after)
