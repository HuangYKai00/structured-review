"""在独立临时副本上验证冻结台账的跨版本续写。"""
from argparse import Namespace
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from review import run
from snapshot import digest


def files(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class Append201(unittest.TestCase):
    def command(self, action, request=None):
        args = Namespace(action=action, case=self.case, inputs=[] if request is None else ["-"])
        with patch("sys.stdin", StringIO(json.dumps(request, ensure_ascii=False))):
            return run(self.root, args)

    def check_readback(self, expected):
        self.assertEqual(self.command("show"), expected)
        summary = self.command("summary")
        self.assertNotIn("unavailable", summary)
        for key in ("revision", "phase", "verdict", "stop", "counts", "stats"):
            self.assertEqual(summary[key], expected[key])

    def check_stopped(self, request, before):
        for action in ("preview", "record"):
            with self.assertRaisesRegex(ValueError, "周期已停止"):
                self.command(action, request)
            self.assertEqual(files(self.root), before)
            with self.assertRaisesRegex(ValueError, "restart_authorization"):
                self.command(action, dict(request, phase="initial"))
            self.assertEqual(files(self.root), before)
        request.update(phase="initial", restart_authorization="仅模拟授权在本次临时副本上重新首审")

    def exercise(self, version, case, phase):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.case = case
        self.root = Path(temp.name).resolve() / "台账 副本"
        shutil.copytree(ROOT / "tests/fixtures" / version, self.root)
        folder = Path("reviews") / case
        before = files(self.root)
        last = sorted((self.root / folder).glob("R*.json"))[-1]
        old = json.loads(last.read_bytes())
        self.check_readback(old)
        self.assertEqual(old["stop"], ["用户限定首轮"] if case == "stopped" else [])
        request = dict(revision=old["revision"], phase=phase, basis=old["basis"], scope=old["scope"],
                       paths=old["snapshot"]["paths"], token=old["snapshot"]["token"],
                       checks=old["checks"], findings=[], events=[])
        if old["stop"]:
            self.check_stopped(request, before)

        # 独立构造期望历史。仅对确认仍失败的样本追加观察或验证结果。
        revision = old["revision"] + 1
        expected = json.loads(last.read_bytes())["issues"]
        first = expected[0]
        if case == "legacy":
            self.assertNotIn("attempt", first["history"][-1])
            event = dict(id="F-001", action="failed", evidence="复核 prototype.html 第 1 行仍仅有关闭按钮")
            request["events"].append(event)
            first.update(state="open", failures=1)
            first["history"].append(dict(event, round=revision, attempt=1))
        elif case in ("stopped", "retry", "calibrated"):
            finding = first["history"][0]["observation"]
            request["findings"].append(finding)
            first["history"].append(dict(round=revision, observation=finding))

        preview = self.command("preview", request)
        self.assertEqual(files(self.root), before)
        self.assertEqual(preview["issues"], expected)
        self.assertEqual(preview["verdict"], old["verdict"])
        self.assertEqual(preview["revision"], revision)
        self.assertEqual(preview["stop"], ["验收结束"] if phase == "acceptance" else [])
        self.assertEqual(preview["request"], request)

        saved = self.command("record", request)
        self.assertEqual(saved["previous"], digest(old))
        self.assertEqual(saved["checksum"], digest({k: v for k, v in saved.items() if k != "checksum"}))
        # 两次计算的时间独立，只有落盘轮次带历史链字段。
        self.assertEqual({k: v for k, v in saved.items() if k not in ("time", "previous", "checksum")},
                         {k: v for k, v in preview.items() if k != "time"})
        self.check_readback(saved)
        after = files(self.root)
        new_file = folder / f"R{revision:06d}.json"
        self.assertEqual(json.loads(after.pop(new_file)[0]), saved)
        self.assertEqual(after, before)

    def test_legacy(self):
        self.exercise("v1.0", "legacy", "regression")

    def test_stopped(self):
        self.exercise("v1.0", "stopped", "supplement")

    def test_mixed(self):
        self.exercise("v1.0.1", "mixed", "regression")

    def test_retry(self):
        self.exercise("v1.0.2", "retry", "supplement")

    def test_archive(self):
        self.exercise("v1.0.3", "archive", "acceptance")

    def test_calibrated(self):
        self.exercise("v1.1", "calibrated", "supplement")

    def test_restored(self):
        self.exercise("v2.0", "restored", "acceptance")

    def test_proven(self):
        self.exercise("v2.0.1", "proven", "regression")

    def test_recurrent_issue(self):
        self.exercise("v2.0.2", "trace", "acceptance")
        self.assertEqual(self.command("patterns")["recurrences"], 1)

    def test_relinked_risk(self):
        self.exercise("v2.0.3", "linked", "acceptance")
        final = self.command("show")
        self.assertEqual(final["issues"][0]["check_ids"], ["AC1", "AC2"])
        self.assertEqual(final["verdict"], "待验证")


if __name__ == "__main__":
    unittest.main()
