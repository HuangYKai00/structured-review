"""T35 目标搜索的独立对照。按字典语义穷举小图，核对目标边及每种可达前态。"""
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "structured-review/scripts"))
from model import normalize
from paths import generate_paths


def edge(key, source, target, **kwargs):
    return {"id": key, "from": source, "to": target, "action": key, **kwargs}


def graph(edges, *, terminals=("Z",), initial=None):
    return normalize(dict(version=2, start="A", states=list("ABCDZ"), terminals=list(terminals),
                          initial=initial or {}, requirements=[], edges=edges))


def step(values, action):
    after, assumptions = values.copy(), {}
    for key, wanted in action["guard"].items():
        if after[key] is None:
            after[key] = assumptions[key] = wanted
        if after[key] != wanted:
            return None, {}
    after.update(action["set"])
    return after, assumptions


def variants(model, focus):
    # 两个三值变量、五个节点，至多 45 个前态。保留未知和假值的区别。
    agenda = [(model["start"], model["initial"])]
    seen, targets = set(), set()
    while agenda:
        node, values = agenda.pop()
        state = node, tuple(sorted(values.items()))
        if state in seen or node in model["terminals"]:
            continue
        seen.add(state)
        for action in model["edges"]:
            if action["from"] != node:
                continue
            after, _ = step(values, action)
            if after is not None:
                if action["id"] in focus:
                    targets.add((state, action["id"]))
                agenda.append((action["to"], after))
    return targets


class FocusSearch(unittest.TestCase):
    def replay(self, model, plan, focus):
        actions = {e["id"]: e for e in model["edges"]}
        found = set()
        for path in plan["paths"]:
            node, values, assumed = model["start"], model["initial"], {}
            self.assertTrue(focus.intersection(path["edges"]))
            for key in path["edges"]:
                self.assertNotIn(node, model["terminals"])
                action = actions[key]
                self.assertEqual(node, action["from"])
                if key in focus:
                    found.add(((node, tuple(sorted(values.items()))), key))
                values, extra = step(values, action)
                self.assertIsNotNone(values)
                assumed.update(extra)
                node = action["to"]
            self.assertEqual((path["end"], path["assumptions"], path["terminal"]),
                             (node, assumed, node in model["terminals"]))
        return found

    def test_random_focus_matches_full_graph_and_dictionary_oracle(self):
        rng = random.Random(20202)

        def assignments():
            return {k: rng.choice((True, False)) for k in "xy" if rng.randrange(3) == 0}

        for case in range(160):
            edges = [edge(str(n), rng.choice("ABCD"), rng.choice("ABCDZ"),
                          guard=assignments(), set=assignments()) for n in range(12)]
            initial = {k: rng.choice((True, False, None)) for k in "xy"}
            model = graph(edges, terminals=("Z",) if case % 4 else (), initial=initial)
            focus = {e["id"] for e in rng.sample(edges, 1 + case % 5)}
            expected = variants(model, focus)
            with self.subTest(case=case, focus=sorted(focus)):
                opts = dict(focus=focus, max_steps=128, max_paths=512, clock=lambda: 0)
                full = generate_paths(model, conservative=True, **opts)
                pruned = generate_paths(model, **opts)
                self.assertEqual(full["uncovered"], pruned["uncovered"])
                self.assertEqual(full["covered"], pruned["covered"])
                for plan in (full, pruned):
                    self.assertEqual(plan["stopped"], [])
                    self.assertEqual(self.replay(model, plan, focus), expected)
                    self.assertEqual(set(plan["covered"]), {key for _, key in expected})
                    self.assertEqual(plan["summary"]["covered_variants"], len(expected))
                    self.assertEqual(plan["summary"]["reachable_variants"], len(expected))

    def test_exit_requires_guarded_detour_after_target(self):
        model = graph([
            edge("进入", "A", "B", guard={"x": False}), edge("目标", "B", "C"),
            edge("完成", "C", "Z", guard={"x": True}),
            edge("重试", "C", "C", set={"x": True}), edge("无关", "A", "D"),
        ], initial={"x": None})
        result = generate_paths(model, focus={"目标"})
        path, = result["paths"]
        self.assertEqual(path["edges"], ["进入", "目标", "重试", "完成"])
        self.assertEqual(path["assumptions"], {"x": False})
        self.assertTrue(path["terminal"])

    def test_unknown_dependency_fallback_searches_but_does_not_count_other_branches(self):
        model = graph([edge("旁路", "A", "B"), edge("延伸", "B", "C"), edge("目标", "A", "Z")])
        model["modules"] = {"未知": None, "已知": []}
        model["edges"][0]["modules"] = ["未知"]
        model["edges"][-1]["modules"] = ["已知"]
        opts = dict(focus={"目标"}, max_steps=1)
        pruned = generate_paths(model, **opts)
        full = generate_paths(model, conservative=True, **opts)
        # 只有保守模式会探索旁路并在 B 触发边界。两版仅将已知目标计入覆盖。
        self.assertEqual(pruned["stopped"], [])
        self.assertEqual(full["stopped"], ["max_steps"])
        self.assertEqual(full["paths"], pruned["paths"])
        self.assertEqual(full["covered"], ["目标"])
        self.assertEqual(full["summary"]["total_edges"], 1)


if __name__ == "__main__":
    unittest.main()
