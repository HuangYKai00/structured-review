"""T60 复现汇合丢路，逐步回放并用小图穷举交叉核验。"""
from itertools import pairwise, permutations, product
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "structured-review/scripts"))
from path_pairs import plan_pairs
from paths import _limits, _Search, generate_paths, compact_paths
from path_pack import pack_paths, unpack_paths
from test_focus202 import edge, graph, step
from test_paths import replay


def plan(m, limit=32, steps=12, clock=lambda: 0):
    limits = _limits(steps, limit, 1000)
    search = _Search(m, steps, 1, clock)
    search.walk()
    return plan_pairs(m, search, limits, set(range(len(m["edges"]))))


def junction():
    return [edge("a", "A", "B"), edge("b", "A", "B"),
            edge("c", "B", "Z"), edge("d", "B", "Z", failure=True)]


def observed(result):
    return {p for r in result["paths"] for p in pairwise(r["edges"])}


def oracle(m, steps):
    # 初值未知时枚举所有赋值，直接按完整动作序列推进，不合并汇合状态。
    keys = [k for k, v in m["initial"].items() if v is None]
    level = [(m["start"], m["initial"] | dict(zip(keys, v)), None)
             for v in product([False, True], repeat=len(keys))]
    pairs = set()
    for _ in range(steps):
        following = []
        for node, values, last in level:
            for e in m["edges"]:
                if e["from"] != node:
                    continue
                after, _ = step(values, e)
                if after is not None:
                    if last is not None:
                        pairs.add((last, e["id"]))
                    following.append((e["to"], after, e["id"]))
        level = following
    return pairs


class PairTests(unittest.TestCase):
    def test_default_unchanged_and_all_orders_keep_failure(self):
        self.assertEqual(len(observed(generate_paths(graph(junction())))), 3)
        for order in permutations(junction()):
            m = graph(list(order))
            full = plan(m)
            self.assertEqual(observed(full), set(product("ab", "cd")))
            self.assertEqual(full["pairs"]["covered"], 4)
            self.assertFalse(full["stopped"])
            half = plan(m, 2)
            self.assertEqual(half["summary"]["covered_edges"], 4)
            self.assertEqual(half["pairs"]["total"], 4)
            self.assertEqual(len(half["pairs"]["uncovered"]), 2)
            self.assertEqual(half["pairs"]["truncated"], ["max_paths"])
            self.assertEqual(half["stopped"], ["max_paths"])
            one = plan(m, 1)
            self.assertEqual(one["paths"][0]["failures"], ["d"])
            self.assertEqual(len(one["uncovered"]), 2)
            self.assertFalse(one["summary"]["executed"])

    def test_guard_after_write_and_assumptions(self):
        m = graph([edge("a", "A", "B", set={"x": False}), edge("b", "A", "B"),
                   edge("c", "B", "Z", guard={"x": True}),
                   edge("d", "B", "Z", guard={"x": False})], initial={"x": None})
        out = plan(m)
        self.assertEqual(out["pairs"]["conflicts"], [["a", "c"]])
        self.assertEqual(observed(out), {("a", "d"), ("b", "c"), ("b", "d")})
        self.assertEqual([p["assumptions"] for p in out["paths"] if p["edges"] == ["b", "c"]],
                         [{"x": True}])
        self.assertFalse(out["pairs"]["uncertain"])

    def test_retry_and_same_state_step_boundary(self):
        m = graph([edge("r", "A", "A", failure=True), edge("ok", "A", "Z")])
        one = plan(m, steps=1)
        self.assertEqual(one["pairs"]["uncertain"], [["r", "r"], ["r", "ok"]])
        self.assertEqual(one["pairs"]["truncated"], ["max_steps"])
        self.assertFalse(one["pairs"]["conflicts"])
        more = plan(m, steps=2)
        self.assertEqual(observed(more), {("r", "r"), ("r", "ok")})
        self.assertTrue(any(not p["terminal"] for p in more["paths"]))

    def test_guard_conflict_separate_from_unrelated_cutoff_and_packing(self):
        m = graph([edge("a", "A", "B", set={"x": False}), edge("b", "B", "Z", guard={"x": True}),
                   edge("c", "A", "C"), edge("d", "C", "D"), edge("e", "D", "Z")],
                  initial={"x": None})
        full = generate_paths(m, max_steps=2, pairs=True)
        self.assertEqual(full["pairs"]["conflicts"], [["a", "b"]])
        self.assertEqual(full["pairs"]["uncertain"], [["d", "e"]])
        self.assertEqual(full["pairs"]["truncated"], ["max_steps"])
        self.assertEqual(compact_paths(full)["pairs"], full["pairs"])
        self.assertEqual(unpack_paths(m, pack_paths(m, full)), full)

    def test_omitted_details_and_limits(self):
        m = graph([edge("in", "A", "B")] + [edge(str(i), "B", "Z") for i in range(36)])
        out = plan(m, 1)
        self.assertEqual(len(out["pairs"]["uncovered"]), 32)
        self.assertEqual(out["pairs"]["omitted"], {"uncovered": 3})
        with patch("path_pairs.MAX_EXPANSIONS", 1):
            limited = plan(m, 1)
        self.assertIn("work_limit", limited["pairs"]["truncated"])
        self.assertFalse(limited["pairs"]["conflicts"])
        timed = plan(m, clock=lambda: 1)
        self.assertFalse(timed["paths"])
        self.assertEqual(timed["pairs"]["truncated"], ["time_ms"])

    def test_random_replay_and_adjacent_oracle(self):
        rng = random.Random(213)

        def flags():
            return {k: rng.choice((False, True)) for k in "xy" if not rng.randrange(3)}

        for _ in range(80):
            m = graph([edge(str(i), rng.choice("ABC"), rng.choice("ABCZ"),
                            guard=flags(), set=flags()) for i in range(9)],
                      initial={k: rng.choice((None, True, False)) for k in "xy"})
            out = plan(m, 512, 4)
            expected = oracle(m, 4)
            self.assertEqual(observed(out), expected)
            self.assertEqual(out["pairs"]["covered"], len(expected))
            self.assertEqual(out["pairs"]["total"], len(expected))
            self.assertFalse(out["pairs"]["uncovered"])
            for p in out["paths"]:
                self.assertLessEqual(len(p["edges"]), 4)
                self.assertEqual(replay(m, p), (p["end"], p["assumptions"]))
