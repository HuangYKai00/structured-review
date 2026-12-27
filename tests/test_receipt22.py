"""从真实 CLI 验证短回执、增量和完整存档。只在临时副本中写入。"""
import json
from argparse import Namespace
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
CLI = SKILL / "scripts/review.py"
sys.path.insert(0, str(SKILL / "scripts"))
from snapshot import digest
from review import run


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="回执 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.req = json.loads((SKILL / "templates/round.json").read_bytes())
        for name in self.req["paths"]:
            (self.root / name).write_text("测试输入", encoding="utf8")
        self.req["token"] = self.cli("scan", "test", *self.req["paths"])["token"]

    def cli(self, *args, code=0):
        r = subprocess.run([sys.executable, "-B", "-X", "utf8", CLI, *args], cwd=self.root,
                           input=json.dumps(self.req), encoding="utf8", capture_output=True, timeout=10)
        self.assertEqual(r.returncode, code, r.stderr)
        return r.stderr if code else json.loads(r.stdout)

    def test_short_mode_never_replaces_saved_round(self):
        preview = self.cli("preview", "test", "-", "--receipt")
        self.assertFalse((self.root / "reviews").exists())
        self.assertFalse(preview["recorded"])
        self.assertEqual(preview["blocking_issues"], ["F-001"])
        self.assertEqual(preview["failed_checks"], ["AC1"])
        self.assertEqual(preview["verdict"], "不通过")
        saved = self.cli("record", "test", "-", "--receipt")
        self.assertEqual(saved, dict(preview, recorded=True))
        self.assertEqual(self.cli("receipt", "test"), saved)
        full = self.cli("show", "test")
        self.assertEqual(full["request"], self.req)
        self.assertLess(len(json.dumps(saved)), len(json.dumps(full)) * 0.4)
        self.assertEqual(self.cli("issue", "test", "F-001")["issue"], full["issues"][0])

    def test_same_archive_bytes_with_or_without_receipt(self):
        archived = []
        with patch("ledger.datetime") as clock:
            clock.now.return_value.isoformat.return_value = "2026-12-27T00:00:00+00:00"
            for case in ("normal", "short"):
                args = Namespace(action="record", case=case, inputs=["-"], receipt=(case == "short"))
                with patch("sys.stdin", StringIO(json.dumps(self.req))):
                    result = run(self.root, args)
                archived.append((self.root / "reviews" / case / "R000001.json").read_bytes())
                if args.receipt:
                    self.assertNotIn("request", result)
                else:
                    self.assertEqual(result, json.loads(archived[-1]))
        self.assertEqual(*archived)

    def test_unavailable_and_conflicting_old_history(self):
        folder = self.root / "reviews/mixed"
        shutil.copytree(ROOT / "tests/fixtures/v1.0.1/reviews/mixed", folder)
        last = {}
        for p in sorted(folder.glob("R*.json")):
            row = json.loads(p.read_bytes())
            row.pop("checksum")
            row["previous"] = digest(last)
            if row["revision"] == 1:
                row.pop("stats")
                row["issues"][0]["history"][0]["observation"]["title"] = "旧标题"
            else:
                row.update(verdict="通过")
                row.pop("stop")
            row["checksum"] = digest(row)
            p.write_text(json.dumps(row), encoding="utf8")
            last = row
        out = self.cli("receipt", "mixed")
        self.assertIsNone(out["verdict"])
        self.assertEqual(out["original_verdict"], "通过")
        self.assertEqual(out["unavailable"], {"1": ["stats"], "2": ["stop"]})
        self.assertIn("F-001.history", out["conflicts"]["2"])
        self.assertEqual(out["pending_checks"], ["AC1", "AC2"])
        self.assertEqual(out["blocking_issues"], ["F-001"])
        self.assertEqual(self.cli("show", "mixed"), last)

    def test_since_preserves_unchanged_risks(self):
        folder = self.root / "reviews/printproof"
        shutil.copytree(ROOT / "tests/fixtures/v2.1.3/project/reviews/printproof", folder)
        out = self.cli("receipt", "printproof", "--since", "1")
        self.assertEqual(out["since"], 1)
        self.assertEqual(out["pending_issues"], ["F-002"])
        self.assertEqual(out["pending_checks"], ["AC2"])
        self.assertEqual(out["blocking_issues"], [])
        self.assertEqual(out["verdict"], "待验证")
        change, = out["delta"]
        self.assertEqual(change["revision"], 2)
        self.assertEqual(change["checks"], {"AC1": "pass"})
        self.assertEqual(change["issues"], {"F-001": "closed"})
        self.assertEqual(change["changes"], ["flow.md"])
        self.assertEqual(self.cli("receipt", "printproof", "--since", "2"), dict(out, since=2, delta=[]))
        first = self.cli("receipt", "printproof", "--since", "0")["delta"][0]
        self.assertEqual(first["checks"], {"AC1": "fail", "AC2": "pending"})
        self.assertEqual(first["blocking_issues"], ["F-001"])
        self.assertEqual(first["pending_issues"], ["F-002"])
        for n in ("-1", "3", "1.0", "bad"):
            self.cli("receipt", "printproof", "--since", n, code=2)

    def test_sparse_identity_and_missing_checks(self):
        row = self.cli("record", "test", "-")
        path = self.root / "reviews/test/R000001.json"
        for field in ("checksum", "checks", "missing_input"):
            row.pop(field)
        row["issues"][0].pop("history")
        row.update(verdict="通过")
        row["checksum"] = digest(row)
        path.write_text(json.dumps(row), encoding="utf8")
        out = self.cli("receipt", "test", "--since", "0")
        self.assertIsNone(out["verdict"])
        self.assertIsNone(out["missing_input"])
        self.assertIn("checks", out["unavailable"]["1"])
        self.assertEqual(out["identities"][0]["id"], "F-001")
        self.assertTrue(out["identities"][0]["blocking"])
        self.assertEqual(self.cli("issue", "test", "F-001")["issue"], row["issues"][0])

    def test_invalid_options_and_failed_projection_do_not_write(self):
        for command in ("record test - --since 1", "record test - --receipt --compact",
                        "scan test --receipt", "receipt test extra", "receipt test --state open",
                        "receipt test --receipt", "record test - --rece"):
            self.cli(*command.split(), code=2)
            self.assertFalse((self.root / "reviews").exists())
        args = Namespace(action="record", case="test", inputs=["-"], receipt=True)
        with patch("sys.stdin", StringIO(json.dumps(self.req))), patch("receipt.Receipt.view", return_value={1j}):
            with self.assertRaises(TypeError):
                run(self.root, args)
        self.assertFalse((self.root / "reviews").exists())

    def test_stop_missing_input_and_tampered_history(self):
        self.req["first_only"] = True
        self.req["paths"].append("missing.txt")
        self.cli("record", "test", "-", "--receipt", code=2)
        self.assertFalse((self.root / "reviews").exists())
        self.req["token"] = self.cli("scan", "test", *self.req["paths"])["token"]
        out = self.cli("record", "test", "-", "--receipt")
        self.assertTrue(out["stop"])
        self.assertTrue(out["missing_input"])
        self.assertEqual(out["required_failures"], ["AC1"])
        path = self.root / "reviews/test/R000001.json"
        row = json.loads(path.read_bytes())
        row.update(stop=[])
        path.write_text(json.dumps(row), encoding="utf8")
        self.assertIn("台账内容已变", self.cli("receipt", "test", "--since", "1", code=2))
