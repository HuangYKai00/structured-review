"""静态路径、守卫和资源上限的独立校验。不读取项目输入或写入台账。"""
from copy import deepcopy
from itertools import product
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "structured-review/scripts"))
from paths import compact_paths, generate_paths, _Search


def edge(name, src, dst, **overrides):
    return {"id": name, "from": src, "to": dst, "guard": {}, "set": {}, "failure": False,
            "requirements": [], "action": name, "modules": [], "evidence": ""} | overrides


def model(edges, initial=None):
    states = ["入口", "处理中", "失败", "完成", "隔离"]
    return dict(version=2, start="入口", states=states, terminals=["完成"], initial=initial or {},
                requirements=["R1", "R2"], edges=edges)


def plain():
    return model([edge("enter", "入口", "处理中"), edge("save", "处理中", "完成", requirements=["R1"]),
                  edge("cancel", "入口", "完成", requirements=["R2"])])


def replay(m, result):
    """独立按字典语义回放，不使用生成器的位掩码与搜索实现。"""
    edges = {edge["id"]: edge for edge in m["edges"]}
    state, values, assumptions = m["start"], m["initial"].copy(), {}
    for name in result["edges"]:
        item = edges[name]
        if item["from"] != state or state in m["terminals"]:
            raise AssertionError((state, item))
        for key, expected in item["guard"].items():
            if values[key] is None:
                values[key] = assumptions[key] = expected
            if values[key] != expected:
                raise AssertionError((state, values, item))
        values.update(item["set"])
        state = item["to"]
    return state, assumptions


class PathTests(unittest.TestCase):
    def test_stable_and_read_only(self):
        original = plain()
        initial = deepcopy(original)
        out = generate_paths(original)
        self.assertEqual(original, initial)
        self.assertEqual(out, generate_paths(initial))
        self.assertEqual([p["edges"] for p in out["paths"]], [["enter", "save"], ["cancel"]])
        self.assertEqual([p["id"] for p in out["paths"]], ["V001", "V002"])
        self.assertEqual(out["covered"], ["enter", "save", "cancel"])
        self.assertFalse(out["summary"]["executed"])
        self.assertFalse(out["summary"]["uncovered_requirements"])
        self.assertFalse(out["stopped"])

    def test_distinct_assignments_preserved_after_plain_coverage(self):
        m = model([edge("提交", "入口", "处理中"),
                   edge("完成", "处理中", "完成"),
                   edge("再试", "处理中", "入口", set={"重试": True})], {"重试": False})
        out = generate_paths(m)
        self.assertIn(["提交", "再试", "提交", "再试", "提交", "完成"], [p["edges"] for p in out["paths"]])
        self.assertEqual(out["summary"]["covered_variants"], 6)
        self.assertEqual(out["summary"]["reachable_variants"], 6)
        budget = generate_paths(m, max_paths=1)
        self.assertFalse(budget["uncovered"])
        self.assertEqual(budget["stopped"], ["max_paths"])
        self.assertLess(budget["summary"]["covered_variants"], 6)

    def test_loop_without_exit_terminates(self):
        m = model([edge("重复", "入口", "入口"), edge("下一步", "入口", "处理中"),
                   edge("上一步", "处理中", "入口")])
        out = generate_paths(m, max_steps=128)
        self.assertFalse(out["stopped"])
        self.assertFalse(out["uncovered"])
        self.assertTrue(all(not p["terminal"] for p in out["paths"]))
        self.assertTrue(all("partial_end" in p for p in compact_paths(out)["paths"]))
        self.assertLessEqual(max(len(p["edges"]) for p in out["paths"]), 2)

    def test_limits_and_evidence_gaps(self):
        steps = generate_paths(plain(), max_steps=1)
        self.assertEqual(steps["stopped"], ["max_steps"])
        self.assertEqual(compact_paths(steps)["uncovered"], {"save": "max_steps"})
        limited = generate_paths(plain(), max_paths=1)
        self.assertEqual(limited["covered"], ["enter", "save"])
        self.assertEqual(compact_paths(limited)["uncovered"], {"cancel": "max_paths"})
        self.assertEqual(limited["summary"]["uncovered_requirements"], ["R2"])
        with patch("paths.MAX_EXPANSIONS", 1):
            capped = generate_paths(plain())
            self.assertEqual(capped["stopped"], ["work_limit"])
            self.assertEqual(capped["uncovered"][0]["code"], "work_limit")

    def test_deadline_never_claims_unreachable(self):
        times = iter([0, 0, 0.002])
        out = generate_paths(plain(), time_ms=1, clock=lambda: next(times))
        self.assertFalse(out["paths"])
        self.assertEqual(out["stopped"], ["time_ms"])
        self.assertEqual([gap["code"] for gap in out["uncovered"]], ["time_ms"] * 3)

    def test_reverse_exit_obeys_step_limit(self):
        m = model([edge("直达", "入口", "失败"), edge("提交", "入口", "处理中"),
                   edge("恢复", "处理中", "失败"), edge("退出", "失败", "完成")])
        search = _Search(m, 2, 1, lambda: 0)
        search.walk()
        self.assertEqual(max(map(len, search.exits().values())), 1)

    def test_focused_paths_use_budget_on_targets_only(self):
        m = plain()
        result = generate_paths(m, focus={"cancel"}, max_paths=1)
        self.assertEqual(result["paths"][0]["edges"], ["cancel"])
        self.assertFalse(result["stopped"])
        self.assertEqual(result["covered"], ["cancel"])
        self.assertEqual(result["summary"]["total_edges"], 1)
        with_prefix = generate_paths(m, focus={"save"}, max_paths=1)
        self.assertEqual(with_prefix["paths"][0]["edges"], ["enter", "save"])
        self.assertEqual(with_prefix["covered"], ["save"])

    def test_random_small_graphs_against_brute_force(self):
        # 非符号穷举两变量全部初值与四步以内的可行动作，作为独立小模型对照。
        rng = random.Random(2040)
        for _ in range(60):
            m = model([], {key: rng.choice([True, False, None]) for key in "xy"})
            for n in range(9):
                def flags():
                    return {key: rng.choice([True, False]) for key in "xy" if rng.randrange(3) == 0}
                m["edges"].append(edge(str(n), rng.choice(m["states"][:3]), rng.choice(m["states"][:4]),
                                       guard=flags(), set=flags()))
            unknown = [key for key, value in m["initial"].items() if value is None]
            level = [(m["start"], m["initial"] | dict(zip(unknown, row)))
                     for row in product([False, True], repeat=len(unknown))]
            reachable = set()
            for _step in range(4):
                next_level = []
                for state, facts in level:
                    for e in m["edges"]:
                        if e["from"] == state and all(facts[k] == x for k, x in e["guard"].items()):
                            reachable.add(e["id"])
                            next_level.append((e["to"], facts | e["set"]))
                level = next_level
            out = generate_paths(m, max_steps=4, max_paths=512)
            self.assertEqual(set(out["covered"]), reachable)
            for p in out["paths"]:
                self.assertLessEqual(len(p["edges"]), 4)
                self.assertEqual(replay(m, p), (p["end"], p["assumptions"]))
