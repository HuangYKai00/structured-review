"""V2.2.0 原生打印前态和缺证据记录。只在隔离副本核对、追加与读回。"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_fixture211 import inventory

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "structured-review/scripts"
sys.path.insert(0, str(SCRIPTS))
from review import read_history
from snapshot import digest

SOURCE = ROOT / "tests/fixtures/v2.2.0/project"
CASE = "sourceprint"
FOLDER = Path("reviews") / CASE


class SourcePrint23(unittest.TestCase):
    def setUp(self):
        before = inventory(SOURCE)
        self.addCleanup(lambda: self.assertEqual(inventory(SOURCE), before))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "跨版 打印核验"
        shutil.copytree(SOURCE, self.root)

    def cli(self, *args, data=None):
        command = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "review.py"), *args]
        proc = subprocess.run(command, cwd=self.root, encoding="utf8", capture_output=True, timeout=12,
                              input=json.dumps(data, ensure_ascii=False) if data is not None else None)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_eight_original_outputs(self):
        before = inventory(self.root)
        baseline = json.loads((ROOT / "tests/v23eval/baseline.json").read_bytes())
        self.assertEqual(baseline["version"], "2.2.0")
        outputs = baseline["ledger"][CASE]
        self.assertEqual(set(outputs), {"show", "summary", "report", "report --blocking",
                                        "patterns", "retrospective", "scan", "issue"})
        for label, (_, expected) in outputs.items():
            with self.subTest(label=label):
                command, *args = label.split()
                text = self.cli(command, CASE, *(["F-001"] if command == "issue" else args))
                self.assertEqual(sha256(text.encode()).hexdigest(), expected)
        self.assertEqual(inventory(self.root), before)

    def test_receipt_and_delta_separate_from_legacy(self):
        before = inventory(self.root)
        outputs = json.loads((ROOT / "tests/v23eval/baseline.json").read_bytes())["extra"][CASE]
        self.assertEqual(set(outputs), {"receipt", "receipt --since 1", "receipt --since 2"})
        for label, (_, expected) in outputs.items():
            action, *flags = label.split()
            text = self.cli(action, CASE, *flags)
            self.assertEqual(sha256(text.encode()).hexdigest(), expected)
            self.assertEqual(json.loads(text)["pending_issues"], ["F-002"])
        self.assertEqual(inventory(self.root), before)

    def test_target_state_and_required_risk_survive_upgrade(self):
        rounds = []
        latest = read_history(self.root, self.root / FOLDER, rounds, for_append=True)
        self.assertEqual([r["verdict"] for r in rounds], ["不通过", "待验证"])
        self.assertEqual([(i["id"], i["state"], i["grade"]) for i in latest["issues"]],
                         [("F-001", "closed", "E2"), ("F-002", "open", "E1")])
        self.assertFalse(latest["issues"][1]["blocking"])
        self.assertEqual(json.loads(self.cli("summary", CASE))["pending_issues"], ["F-002"])
        self.assertEqual(latest["changes"], ["flow.txt"])
        current = (self.root / "flow.txt").read_bytes()
        old = current.replace("要求x=1，x清零".encode(), "，x清零".encode())
        for i, (data, expected) in enumerate(((old, {"AD": [True], "BD": [False]}), (current, {"AD": [True]}))):
            self.assertEqual(sha256(data).hexdigest(), rounds[i]["snapshot"]["files"]["flow.txt"])
            (self.root / "flow.txt").write_bytes(data)
            plan = json.loads(self.cli("paths", "flow.txt", "--source-text", "--target", "D", "--observe", "x", "--brief"))
            self.assertEqual(dict(zip(plan["paths"], plan["witness"]["before"], strict=True)), expected)
            self.assertFalse(plan["executed"])

    def test_acceptance_only_after_independent_record(self):
        latest = json.loads(self.cli("show", CASE))
        req = dict(latest["request"], revision=2, phase="acceptance", findings=[], events=[])
        before = inventory(self.root)
        pending = json.loads(self.cli("preview", CASE, "-", data=req))
        self.assertEqual(pending["verdict"], "待验证")
        self.assertEqual(inventory(self.root), before)

        evidence = "合成打印版 3 的任务 T8 连续提交两次，计数从零增至一，第二次仍为一"
        (self.root / "trace.txt").write_bytes((evidence + "\n").encode())
        scan = json.loads(self.cli("scan", CASE))
        self.assertEqual(scan["changes"], ["trace.txt"])
        req.update(token=scan["token"], events=[dict(id="F-002", action="reject", evidence=evidence,
                                                       decision="同版记录已排除重复出单风险")])
        req["checks"] = [
            dict(latest["checks"][0], rechecked="核对流程摘要未改变，复查 D 仍先判断已复核再清零"),
            dict(latest["checks"][1], observed="runtime", result="pass", evidence=evidence, environment="合成打印版 3"),
        ]
        before = inventory(self.root)
        preview = json.loads(self.cli("preview", CASE, "-", data=req))
        self.assertEqual(inventory(self.root), before)
        receipt = json.loads(self.cli("record", CASE, "-", "--receipt", data=req))
        self.assertEqual(receipt, json.loads(self.cli("receipt", CASE)))
        delta = json.loads(self.cli("receipt", CASE, "--since", "2"))["delta"]
        self.assertEqual([d["issues"] for d in delta], [{"F-002": "rejected"}])
        saved = json.loads(self.cli("show", CASE))
        self.assertEqual(saved["issues"], preview["issues"])
        self.assertEqual((saved["revision"], saved["previous"], saved["verdict"]), (3, digest(latest), "通过"))
        self.assertEqual(saved["stop"], ["验收结束"])
        self.assertEqual(saved["issues"][0], latest["issues"][0])
        risk = saved["issues"][1]
        self.assertEqual((risk["state"], risk["history"][-1]["evidence"]), ("rejected", evidence))
        self.assertEqual(risk["history"][:-1], latest["issues"][1]["history"])
        for key in ("id", "fingerprint", "first", "grade", "check_ids"):
            self.assertEqual(risk[key], latest["issues"][1][key])
        self.assertEqual(read_history(self.root, self.root / FOLDER, for_append=True), saved)
        after = inventory(self.root)
        self.assertEqual(json.loads(after.pop(FOLDER / "R000003.json")[0]), saved)
        self.assertEqual(after, before)
