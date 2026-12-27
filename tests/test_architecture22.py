"""锁定独立运行、单向依赖、显式触发和增量回执边界。"""
import ast
from graphlib import TopologicalSorter
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0,str(SCRIPTS))
from receipt import Receipt
from review_args import parse_args
from review import run
from snapshot import parse_input


class Contracts22(unittest.TestCase):
    def test_acyclic_imports_including_function_local_imports(self):
        modules = {p.stem:p for p in SCRIPTS.glob("*.py")}
        edges = {}
        for name,path in modules.items():
            deps = set()
            for node in ast.walk(ast.parse(path.read_text("utf8"))):
                if isinstance(node,ast.ImportFrom):
                    deps.add(node.module)
                if isinstance(node,ast.Import):
                    deps.update(n.name for n in node.names)
            edges[name] = deps & modules.keys()
        self.assertEqual(set(TopologicalSorter(edges).static_order()),set(modules))

    def test_manual_and_neighbor_triggers(self):
        settings = (SKILL/"agents/openai.yaml").read_text("utf8")
        self.assertIn("$structured-review",settings)
        self.assertIn("allow_implicit_invocation: true",settings)
        cases = json.loads((ROOT/"tests/fixtures/route-cases.json").read_bytes())
        self.assertTrue({"tdd","codebase-design","improve-codebase-architecture","handoff",
                         "test-scenarios","skill-judge"} <= {r["owner"] for r in cases})
        self.assertTrue(any(r["prompt"].startswith("$structured-review ") and
                            r["owner"]=="structured-review" for r in cases))

    def test_incremental_pending_and_gaps(self):
        project = ROOT/"tests/fixtures/v2.1.3/project"
        for since in (0,1,2):
            with patch("sys.argv",["review.py","receipt","printproof","--since",str(since)]):
                view = run(project,parse_args())
            self.assertEqual([r["revision"] for r in view["delta"]],list(range(since+1,3)))
            self.assertIn("F-002",view["pending_issues"])
            self.assertEqual(view["verdict"],"待验证")
        trial = Receipt("printproof",0)
        for file in sorted((project/"reviews/printproof").glob("R*.json")):
            row = parse_input(file.read_text("utf8"))
            if row["revision"]==1:
                row.pop("checks")
                row["issues"][0]["title"] = "新版核对前的旧标题"
            trial.append(row)
        view = trial.view(True)
        self.assertIsNone(view["verdict"])
        self.assertIn("1",view["unavailable"])
        self.assertEqual(view["original_verdict"],"待验证")
        self.assertIn("F-002",view["pending_issues"])

    def test_reject_mixed_modes(self):
        for args in (["model","test","--receipt"],["show","test","--since","0"],
                     ["impact","test","--source-text"],["receipt","test","--since","-1"]):
            with patch("sys.argv",["review.py",*args]), self.assertRaises(ValueError):
                parse_args()
