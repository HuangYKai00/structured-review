"""核对安装包内低频资源的按需入口和文档示例，不写项目台账。"""
from pathlib import Path
import re
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from ledger import advance
from severity import classify
from snapshot import parse_input


def examples(stem):
    text = (SKILL / "references" / (stem + ".md")).read_text("utf8")
    return [parse_input(raw) for raw in re.findall(r"```json\n(.*?)\n```", text, re.S)]


class ResourceExamples(unittest.TestCase):
    def test_extended_report_routes(self):
        folder = SKILL / "templates"
        report = (folder / "review-report.md").read_text("utf8")
        links = set(re.findall(r"\]\(([^)]+)\)", report))
        self.assertTrue({"review-plan.md", "issue-ledger.md", "coverage-matrix.md"} <= links)
        for name in links:
            path = (folder / name).resolve()
            self.assertTrue(path.is_relative_to(SKILL.resolve()) and path.is_file(), name)
        ledger = (folder / "issue-ledger.md").read_text("utf8")
        self.assertIn("阻塞", report)
        self.assertIn("阻塞", ledger)

    def test_history_does_not_depend_on_model_syntax(self):
        guide = (SKILL / "references/persistence.md").read_text("utf8")
        for name in ("retrospective", "patterns", "missed", "null", "--blocking"):
            self.assertIn(name, guide)
        for name in ("modeling.md", "retrospective.md", "record-events.md"):
            self.assertNotIn(name, guide)

    def test_severity_examples(self):
        loss, proof = examples("record-schema")
        self.assertEqual(classify(loss)["level"], "P0")
        result = classify(dict(grade="E3", impact="local", required_failed=True,
                               evidence="同一单据重复显示", **proof))
        self.assertEqual((result["level"], result["grade"], result["blocking"]), ("P2", "E3", True))

    def test_documented_event_pair_can_close_after_retest(self):
        events, = examples("record-events")
        req = parse_input((SKILL / "templates/round.json").read_text("utf8"))
        snap = dict(paths=req["paths"], files={"spec.md": "a"*64}, token=req["token"])
        prior = advance({}, req, snap)
        req = dict(req, phase="regression", revision=1, events=events, findings=[],
                   checks=[dict(req["checks"][0], result="pass", evidence=events[1]["evidence"])])
        saved = advance(prior, req, snap)
        self.assertEqual(saved["issues"][0]["state"], "closed")
        self.assertEqual(prior["issues"][0]["state"], "open")
