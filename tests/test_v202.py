"""V2.0.2 目标路径、安装包接口及同题对照。仅在临时目录调用 CLI。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
sys.path.insert(0, str(ROOT / "tools"))
import eval_v202 as assessment
import path_benchmark
from model import normalize
from path_search import _Search
from path_selection import select_paths
from paths import _limits, compact_paths, generate_paths
from report import render
from review import read_history


class TargetPaths(unittest.TestCase):
    def test_work_budget_is_spent_only_on_relevant_edges(self):
        model = normalize(path_benchmark.pressure("straight"))
        targets = {i for i, edge in enumerate(model["edges"]) if edge["id"] == "hit"}
        search = _Search(model, 12, 1, lambda: 0)
        search.walk(targets, expansions=9)
        self.assertIsNone(search.interrupted)
        self.assertEqual(len(search.prefix), 10)
        self.assertTrue(all(state[0] != "X" for state in search.prefix))
        self.assertEqual(len(search.rules), 9)
        all_edges = _Search(model, 12, 1, lambda: 0)
        all_edges.walk(expansions=9)
        self.assertEqual(all_edges.interrupted, "work_limit")
        self.assertTrue(targets.isdisjoint(all_edges.witnesses))

    def test_budget_and_timeout_during_structural_analysis(self):
        self.assertEqual(_limits(128, 512, 30000), dict(max_steps=128, max_paths=512, time_ms=30000))
        clock = iter([0, 0, 0.002])
        plan = generate_paths(normalize(path_benchmark.pressure("straight")), time_ms=1,
                              focus={"hit"}, clock=lambda: next(clock))
        self.assertEqual(plan["stopped"], ["time_ms"])
        self.assertEqual(compact_paths(plan)["uncovered"], {"hit":"time_ms"})
        self.assertFalse(plan["paths"])

    def test_selection_preserves_retry_and_filters_prefix_variants(self):
        model = normalize(path_benchmark.pressure("retry"))
        target = next(i for i, e in enumerate(model["edges"]) if e["id"] == "hit")
        search = _Search(model, 12, 1, lambda: 0)
        search.walk({target})
        search.witnesses = {target: search.witnesses[target]}
        chosen, variants = select_paths(search, 1, {target})
        self.assertEqual(len(chosen), 1)
        self.assertEqual(len(variants), 2)
        self.assertEqual({index for _, index in variants}, {target})
        self.assertEqual([model["edges"][i]["id"] for i in chosen[0][-5:]],
                         ["hit", "error", "reset", "hit", "finish"])

    def test_compact_projection_preserves_limit_and_order(self):
        model = normalize(path_benchmark.pressure("straight"))
        model["initial"]["ok"] = None
        result = generate_paths(model, focus={"hit"}, max_steps=8)
        before = deepcopy(result)
        compact = compact_paths(result)
        self.assertEqual(before, result)
        self.assertEqual(compact["stopped"], ["max_steps"])
        self.assertEqual(compact["paths"], [dict(id="V001", edges=[f"p{i}" for i in range(7)]+["hit"],
                                                 assumptions={"ok":True}, partial_end="Y")])
        self.assertFalse(compact["summary"]["executed"])

    def impact(self, model, steps=12):
        with tempfile.TemporaryDirectory() as folder:
            cmd = [sys.executable, "-B", "-X", "utf8", SKILL / "scripts/review.py",
                   "impact", "-", "目标", "--max-paths", "1", "--max-steps", str(steps)]
            done = subprocess.run(cmd, cwd=folder, input=json.dumps(model), capture_output=True,
                                  encoding="utf8", timeout=15, check=True)
            self.assertFalse(list(Path(folder).iterdir()))
            return json.loads(done.stdout)

    def test_cli_target_pressure_and_gaps(self):
        for name, steps, reason in (("straight", 12, None), ("retry", 12, None),
                                    ("blocked", 12, "guard"), ("short", 7, "max_steps")):
            with self.subTest(name=name):
                out = self.impact(path_benchmark.pressure(name), steps)
                self.assertEqual(out["affected_edges"], ["hit"])
                self.assertFalse(out["executed"])
                self.assertEqual(out["stopped"], ["max_steps"] if steps == 7 else [])
                if reason:
                    self.assertEqual(out["uncovered"][0]["code"], reason)
                    self.assertFalse(out["affected_paths"])
                else:
                    path, = out["affected_paths"]
                    self.assertTrue(path["terminal"])
                    self.assertEqual(path["edges"].count("hit"), 2 if name == "retry" else 1)
                    self.assertEqual(path["edges"][-1], "finish")
                    self.assertFalse(out["uncovered"])

    def test_cli_unknown_relationships_retain_full_search(self):
        model = path_benchmark.pressure("straight")
        model["edges"][-2].update({"from":"A", "to":"Z"})
        model["edges"] = model["edges"][:2] + [model["edges"][-2]]
        self.assertFalse(self.impact(model, 1)["stopped"])
        for missing in ("dependencies", "mapping"):
            data = deepcopy(model)
            if missing == "dependencies":
                data["modules"]["旁路"] = None
            else:
                data["edges"][0]["modules"] = []
            out = self.impact(data, 1)
            self.assertTrue(out["gaps"])
            self.assertEqual(out["stopped"], ["max_steps"])
            self.assertEqual(out["affected_edges"], ["hit"])
            self.assertEqual(out["affected_paths"][0]["edges"], ["hit"])


class Regression202(unittest.TestCase):
    def test_paired_paths_and_controls(self):
        before = assessment.read("paths-v2.0.1")
        now = assessment.read("paths-v2.0.2")
        self.assertEqual(before["standard"], now["standard"])
        self.assertEqual(path_benchmark.evaluate(SKILL), now)
        self.assertEqual(len(before["focus"]), 4)
        for row in before["focus"].values():
            self.assertEqual(row["stopped"], ["work_limit"])
        self.assertEqual(now["focus"]["retry"]["paths"][0]["failures"], ["error"])

    def test_archived_proof_and_report(self):
        base = json.loads((ROOT / "tools/records-v2.0.1.json").read_text("utf8"))
        groups = sorted(p for p in (ROOT / "tests/fixtures").glob("v*/reviews/*")
                        if p.parent.parent.name not in {"v2.0.2", "v2.0.3"})
        self.assertEqual({g.name for g in groups}, set(base) - {"large"})
        history = []
        for folder in groups:
            row = read_history(folder.parent.parent.resolve(), folder.resolve(), history, for_append=True)
            expected = base[folder.name]
            for key, body in (("sha256", json.dumps(row, ensure_ascii=False, indent=2)),
                              ("report_sha256", render(row))):
                self.assertEqual(hashlib.sha256((body + "\n").encode()).hexdigest(), expected[key])
        self.assertEqual(len(history), 13)
        self.assertEqual(history[-1]["issues"][0]["history"][-1]["observation"]["reproduction"]["origin"],
                         "provided")

    def test_paired_score_replay(self):
        frozen = (assessment.DATA / "v2.0.2.json").read_text("utf8")
        self.assertEqual(hashlib.sha256(frozen.encode()).hexdigest(),
                         "dc0d81767426279d2b097d5e4d65bd179b99582b2e13bbda76f7050b607a28fe")
        archived = assessment.read("scores")
        for arm in "lmno":
            for row in archived[arm]["runs"]:
                self.assertGreater(min(row["input_tokens"], row["output_tokens"]), 0)
                row.update(input_tokens=0, output_tokens=0)
            result = assessment.evaluate(arm, lambda _: [])
            self.assertEqual(result, archived[arm])
            self.assertFalse(result["grade_drift"] or result["level_drift"])
            for row in result["runs"]:
                self.assertFalse(row["grade_errors"] or row["deviations"] or row["clean_flagged"])
                if arm in "mo":
                    self.assertEqual(sum(row["chains"].values()), 6)
                else:
                    self.assertEqual(row["e3_source_prefix"], {"26.1":"所给记录", "34.1":"所给记录"})
