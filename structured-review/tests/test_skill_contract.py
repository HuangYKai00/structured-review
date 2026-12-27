"""安装后可在包根目录用 python -B -m unittest discover -s tests 验证核心契约。"""
from argparse import Namespace
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from model import parse_model
from path_target import route
from paths import generate_paths
from review import run
from source_model import parse_source
from validate import validate_finding, check_links


class ControlledSource(unittest.TestCase):
	def test_explicit_guard_or_reject(self):
		text = "初值x?。A·柜台/确认0→9要求x=1，x清零。"
		plan = generate_paths(parse_source(text), target="A", observe=["x"])
		self.assertEqual(plan["witness"]["before"], [[True]])
		with self.assertRaises(ValueError):
			parse_source(text.replace("要求", "也许"))
		self.assertEqual(route(dict(reliable=True, recovery=True)), "deep")


class SafetyContracts(unittest.TestCase):
	def test_no_placeholder_state(self):
		with self.assertRaisesRegex(ValueError, "第 5 行.*到达"):
			parse_model("入口：A\n终点：Z\n需求：R\n起点|动作|到达|需求\nA|提交|-|R\n-|完成|Z|R")

	def test_required_failure_even_without_severity_basis(self):
		req = json.loads((SKILL / "templates/round.json").read_bytes())
		issue = dict(req["findings"][0], level="P2", blocking=False)
		with self.assertRaisesRegex(ValueError, "必要项.*阻塞"):
			check_links(issue, {"AC1": req["checks"][0]}, "initial", new=True)


class LedgerContracts(unittest.TestCase):
	def setUp(self):
		self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))

	def test_legacy_template_and_runtime_proof(self):
		item = self.req["findings"][0]
		key = validate_finding(item)
		item["grade"] = "E3"
		with self.assertRaisesRegex(ValueError, "E3"):
			validate_finding(item)
		item["reproduction"] = dict(origin="provided", environment="测试版", steps="导入", result="仅能关闭")
		self.assertEqual(validate_finding(item), key)


	def test_install(self):
		req = self.req
		with tempfile.TemporaryDirectory() as folder:
			root = Path(folder).resolve()
			for name in req["paths"]:
				(root / name).write_text("测试输入", "utf8")
			def call(action, *args):
				with patch("sys.stdin", StringIO(json.dumps(req))):
					return run(root, Namespace(action=action, case="check", inputs=list(args)))
			req["token"] = call("scan", *req["paths"])["token"]
			self.assertEqual(call("preview", "-")["verdict"], "不通过")
			self.assertFalse((root / "reviews").exists())
			self.assertEqual(call("record", "-"), call("show"))
			self.assertEqual(call("receipt")["failed_checks"], ["AC1"])
