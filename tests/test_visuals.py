"""无头报告测试，使用冻结台账副本。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from base64 import b64encode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
from visuals import flow, html_report

FIXTURE = ROOT / "tests/fixtures/v1.0.1/reviews/mixed"
MODEL = {
    "states": ["开始", "失败页", "列表", "未开放"],
    "start": "开始",
    "edges": [
        {"from": "开始", "to": "失败页", "action": "解析错误", "failure": True},
        {"from": "失败页", "to": "开始", "action": "返回", "evidence": "可重试"},
        {"from": "开始", "to": "列表", "action": "成功", "evidence": "已完成"}],
}
DANGER = '</script><img src="http://example.invalid/x" onerror="window.bad=1">& "原文"'


def samples():
    return [json.loads(f.read_text("utf8")) for f in sorted(FIXTURE.glob("R*.json"))]


def demo():
    rows = samples()
    rows[-1]["issues"][0]["evidence"] = DANGER
    rows[-1]["issues"][0].update(grade="E3", reproduction=dict(
        origin="provided", environment="回归测试版", steps="解析失败后重试", result=DANGER))
    rows[-1]["unavailable"] = ["示例缺口"]
    rows[-1]["issues"][0]["history"].append({"round": 2, "observation": {
        "grade":"E3", "evidence":"补充运行证据", "reproduction":dict(
            origin="executed", environment="补证环境", steps="再次解析", result=DANGER)}})
    rows[-1]["issues"][0]["history"].append(None)
    rows[-1]["checks"][0]["evidence"] = DANGER
    return html_report(rows, MODEL)


class ReportTests(unittest.TestCase):
    def test_flow_marks_cycle_and_inaccessible(self):
        spec = deepcopy(MODEL)
        chart = flow(spec)
        self.assertIn('S0["入口 · 开始"]', chart)
        self.assertIn('S3["不可达 · 未开放"]', chart)
        self.assertIn('S0 -->|"失败 · 缺证据 · 解析错误"| S1', chart)
        self.assertIn('S1 -->|"返回"| S0', chart)
        self.assertEqual(chart.count("不可达"), 1)
        self.assertEqual(chart.count("缺证据"), 1)
        self.assertEqual(spec, MODEL)

    def test_model_validation(self):
        for value in ([], {}, dict(MODEL, start="未知"), dict(MODEL, states=["开始", "开始"]),
                      dict(MODEL, states=["开始", None]), dict(MODEL, edges=["错误"]),
                      dict(MODEL, edges=[dict(MODEL["edges"][0], to="未知")]),
                      dict(MODEL, edges=[dict(MODEL["edges"][0], failure="yes")]),
                      dict(MODEL, edges=[dict(MODEL["edges"][0], evidence={})])):
            with self.subTest(value=value), self.assertRaises(ValueError):
                flow(value)

    def test_no_model_table(self):
        samples_ = samples()
        samples_[-1]["checks"][0]["evidence"] = "边界 | 确认\n<b>未通过</b>"
        matrix = flow(None, samples_)
        self.assertIn("| AC1 |", matrix)
        self.assertIn("边界 ｜ 确认 &lt;b&gt;", matrix)
        self.assertNotIn("\n<b>", matrix)
        self.assertIn("未记录", flow(None))
        self.assertNotIn("flowchart LR", html_report(samples_))

    def test_model_not_executable(self):
        spec = deepcopy(MODEL)
        spec["edges"][0]["action"] = 'x"| S0\nclick S0 "javascript:bad()"\n%%{init}%%'
        chart = flow(spec)
        self.assertNotIn("\nclick", chart)
        self.assertNotIn("javascript:", chart)
        self.assertNotIn("%%", chart)
        self.assertIn("＂｜", chart)

    def test_all_frozen_reports(self):
        for folder in sorted((ROOT / "tests/fixtures").glob("v*/reviews/*")):
            with self.subTest(folder=folder.name):
                rows = [json.loads(f.read_text("utf8")) for f in sorted(folder.glob("R*.json"))]
                page = html_report(rows, MODEL)
                data = json.loads(re.search(r'id="data">(.*?)</script>', page).group(1))
                for row, view in zip(rows, data["rounds"], strict=True):
                    self.assertEqual(row["verdict"], view["verdict"])
                    self.assertEqual(row["issues"], view["issues"])
                    self.assertEqual(row["checks"], view["checks"])

    def test_rounds_and_missing_fields(self):
        rows = samples()
        del rows[0]["issues"][0]["history"]
        del rows[0]["checks"][0]["evidence"]
        original = deepcopy(rows)
        page = html_report(rows)
        data = json.loads(re.search(r'id="data">(.*?)</script>', page).group(1))
        for before, after in zip(rows, data["rounds"], strict=True):
            self.assertNotIn("request", after)
            for key in ["verdict", "revision", "issues", "checks"]:
                self.assertEqual(before[key], after[key])
        self.assertEqual(rows, original)
        with self.assertRaisesRegex(ValueError, "无审查记录"):
            html_report([])

    def test_escaped_data_with_script_hash(self):
        page = demo()
        self.assertNotIn(DANGER, page)
        self.assertEqual(page.count("</script>"), 2)
        payload = json.loads(re.search(r'id="data">(.*?)</script>', page).group(1))
        self.assertEqual(payload["rounds"][-1]["issues"][0]["evidence"], DANGER)
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        digest = b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertNotIn("innerHTML", script)


if __name__ == "__main__":
    if sys.argv[1:] == ["--demo"]:
        print(demo())
    else:
        unittest.main()
