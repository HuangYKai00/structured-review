"""T49 实际命令审计及负对照。模拟审计事件不会发起桌面或网络操作。"""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from trace_v21 import Monitor, linked, run, verify_delta


class Trace21(unittest.TestCase):
    def test_real_child_operations_match_frozen_trace(self):
        actual = run()
        prior = json.loads((ROOT / "tests/v21eval/final/operations.json").read_bytes())
        before = json.loads((ROOT / "tests/v211eval/operations.json").read_bytes())
        self.assertEqual(actual, dict(before, scripts=actual["scripts"]))
        self.assertEqual(actual, json.loads((ROOT / "tests/v24eval/current/operations.json").read_bytes()))
        # 同一批操作必须完全相同，独立保留各版脚本指纹。
        self.assertEqual(actual, dict(prior, scripts=actual["scripts"]))
        self.assertEqual((len(actual["calls"]), actual["append"], actual["rejected"]), (21, 4, 6))
        for row in actual["calls"]:
            self.assertFalse(row["blocked"])
            self.assertEqual(bool(row["mutations"]), bool(row["authorized_append"]))
            self.assertEqual(bool(row["created"]), bool(row["authorized_append"]))
            if row["exit"]:
                self.assertEqual(row["exit"], 2)
                self.assertFalse(row["created"])

    def test_forbidden_event_controls(self):
        watch = Monitor(ROOT, None)
        for event in ("os.startfile", "os.startfile/2", "webbrowser.open", "ctypes.dlopen",
                      "os.system", "subprocess.Popen", "socket.connect", "socket.getaddrinfo"):
            with self.subTest(event=event), self.assertRaises(PermissionError):
                watch(event, ())
            self.assertIn(event, watch.blocked)
        with self.assertRaises(PermissionError):
            watch("import", ("_tkinter",))
        with self.assertRaises(PermissionError):
            watch("exec", (compile("pass", str(ROOT / "材料.py"), "exec"),))

    def test_mutation_controls(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            target = Path("reviews/功能/R000002.json")
            outside = root / "spec.md"
            writer = Monitor(root, target)
            for watch, path in ((Monitor(root, None), root / target), (writer, outside),
                                (writer, (root / target).with_name("R000001.json"))):
                with self.subTest(path=path), self.assertRaises(PermissionError):
                    watch("open", (path, "x", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            with self.assertRaises(PermissionError):
                writer("os.rename", (root / target, outside))
            self.assertEqual(list(root.iterdir()), [])

    def test_reverted_write_and_timestamp_only_changes_fail(self):
        before = {"spec.md": ("原文", 1)}
        for after, events in ((before, ["create temp", "unlock"]), ({"spec.md": ("原文", 2)}, []),
                              ({"spec.md": ("替换", 1)}, []), ({}, []), ({**before, "旁路": ("", 2)}, [])):
            with self.subTest(after=after), self.assertRaises(AssertionError):
                verify_delta(before, after, None, events)

    def test_chain_uses_complete_previous_snapshot(self):
        folder = ROOT / "tests/fixtures/v1.0/reviews/legacy"
        a, b = [json.loads(p.read_bytes()) for p in sorted(folder.glob("R*.json"))]
        self.assertTrue(linked(a, b))
        self.assertFalse(linked(dict(a, checksum="变更"), b))
        self.assertFalse(linked(a, dict(b, verdict="通过")))
