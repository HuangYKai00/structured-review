"""资源可达性及触发描述的静态契约。实际模型路由另行评测。"""
import ast
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
MAIN = (SKILL / "SKILL.md").read_text("utf8")
ROUTES = json.loads((ROOT / "tests/fixtures/route-cases.json").read_text("utf8"))
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def linked(text):
    return dict(LINK.findall(text))


class ResourceTests(unittest.TestCase):
    def test_paths_are_local_and_complete(self):
        links = linked(MAIN)
        for name, path in LINK.findall(MAIN):
            dest = (SKILL / path).resolve()
            self.assertTrue(dest.is_relative_to(SKILL.resolve()) and dest.is_file(), (name, path))
        self.assertEqual(links["入口"], "scripts/review.py")
        self.assertEqual(links["请求模板"], "templates/round.json")
        for p in (*SKILL.glob("checklists/*.md"), *SKILL.glob("references/*.md")):
            self.assertIn(p.relative_to(SKILL).as_posix(), links.values())
        # 对照测量中列出的全套按需资源，避免路径变更后成本清单失效。
        baseline = json.loads((ROOT / "tools/context-v1.0.1.json").read_text("utf8"))
        for route in baseline["routes"].values():
            self.assertLessEqual(set(route["files"]), {"SKILL.md", *links.values()})

    def test_transitive_scripts(self):
        scripts = SKILL / "scripts"
        modules = {p.stem: p for p in scripts.glob("*.py")}
        queue = ["review"]
        reached = set()
        while queue:
            module = queue.pop()
            if module in reached:
                continue
            reached.add(module)
            tree = ast.parse(modules[module].read_text("utf8"))
            for n in ast.walk(tree):
                if isinstance(n, ast.ImportFrom):
                    dependencies = [n.module]
                elif isinstance(n, ast.Import):
                    dependencies = [d.name for d in n.names]
                else:
                    continue
                for dep in dependencies:
                    name = dep.split(".")[0]
                    if name not in sys.stdlib_module_names:
                        self.assertIn(name, modules, (module, name))
                        queue.append(name)
        self.assertEqual(reached, set(modules))
        self.assertTrue({"snapshot", "ledger", "validate", "verdict", "lifecycle", "report", "queries"} <= reached)

    def test_stage_and_depth_are_independent(self):
        def rule(name):
            return next(line for line in MAIN.splitlines() if line.startswith("- " + name))

        self.assertEqual(set(linked(rule("对象"))), {"需求", "流程", "原型", "规划", "实现"})
        self.assertEqual(set(linked(rule("阶段"))), {"回归清单", "增量规则", "验收清单", "裁决"})
        self.assertEqual(set(linked(rule("深度"))), {"协议"})
        self.assertIn("快速", rule("深度"))
        self.assertIn("标准（默认）", rule("深度"))
        self.assertIn("无历史可独立验收", rule("阶段"))
        self.assertIn("只查第一轮就交付并停", MAIN)
        self.assertIn("正式缺陷仅 E2", MAIN)
        self.assertIn("默认只读", MAIN)

    def test_routing_targets_match_their_purpose(self):
        links = linked(MAIN)
        targets = {
            "需求": "requirements", "流程": "workflow", "原型": "prototype",
            "规划": "planning", "实现": "implementation", "回归清单": "regression",
            "验收清单": "acceptance",
        }
        rules = {
            "增量规则": "incremental-review", "裁决": "acceptance", "协议": "review-protocol",
            "查询": "persistence", "字段": "record-schema", "事件": "record-events",
            "证据规则": "evidence-policy", "去重": "deduplication", "停止条件": "stop-conditions",
        }
        for folder, mapping in (("checklists", targets), ("references", rules)):
            for label, stem in mapping.items():
                self.assertEqual(links[label], f"{folder}/{stem}.md")
        self.assertIn("复审用[回归清单]", MAIN)
        self.assertIn("验收用[验收清单]", MAIN)
        self.assertIn("深度按[协议]", MAIN)

    def test_read_only_route_skips_writer_docs(self):
        record = next(line for line in MAIN.splitlines() if line.startswith("- 记录"))
        read, write = record.split("获准保存才")
        self.assertIn("临时对话跳过台账", read)
        self.assertEqual(set(linked(read)), {"查询", "入口"})
        schema, events = write.split("有事件再读")
        self.assertEqual(set(linked(schema)), {"字段", "请求模板"})
        self.assertEqual(set(linked(events)), {"事件"})
        guide = (SKILL / linked(read)["查询"]).read_text("utf8")
        self.assertNotIn("record-events.md", guide)
        for name in ("summary", "issues", "issue", "changes", "pending", "scan", "show", "report"):
            self.assertRegex(guide, rf"\b{name}\b")

    def test_neighbor_cues_and_route_examples(self):
        desc = next(line for line in MAIN.splitlines() if line.startswith("description:"))
        positive, negative = desc.split("仅编写", 1)
        self.assertIn("不接管", negative)
        links = linked(MAIN)
        for case in ROUTES:
            with self.subTest(prompt=case["prompt"]):
                active = case["owner"] == "structured-review"
                for cue in case["cues"]:
                    self.assertIn(cue, positive if active else "仅编写" + negative)
                if active:
                    self.assertLessEqual(set(case["route"] + case["skip"]), set(links))
                    self.assertFalse(set(case["route"]) & set(case["skip"]))
                elif "$" in case["prompt"]:
                    self.assertIn("$" + case["owner"], case["prompt"])
