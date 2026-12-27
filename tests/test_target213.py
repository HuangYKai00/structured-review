"""验证路由、目标前态、按预算回退、原命令与新旧路径包。"""
from pathlib import Path
import json
import random
import subprocess
import sys
import tempfile
import unittest

from test_focus202 import graph, edge, step
from path_target import route
from paths import generate_paths
from path_brief import restore_brief
from path_pack import unpack_paths
from snapshot import digest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT/"structured-review/scripts/review.py"


def example():
    return graph([edge("a","A","B",set={"x": True}), edge("b","A","B",set={"x": False}),
                  edge("f","B","Z",guard={"y":True},set={"x":True},evidence="需求第3条")],
                 initial={"x":None,"y":None})


def oracle(model, limit):
    # 整个状态空间逐层遍历，无位掩码，单独复核目标前态及最短长度。
    states = {(model["start"], tuple(model["initial"].items()))}
    result = {}
    for i in range(1,limit+1):
        nxt = set()
        for node, values in states:
            for e in model["edges"]:
                if e["from"] != node:
                    continue
                after, assumptions = step(dict(values), e)
                if after is None:
                    continue
                if e["id"] == "goal":
                    pre = dict(values) | assumptions
                    result.setdefault((pre["x"],pre["y"]),i)
                nxt.add((e["to"],tuple(after.items())))
        states = nxt
    return result


class Targets(unittest.TestCase):
    def test_precedes_writes_and_respects_guard(self):
        m = example()
        result = generate_paths(m, target="f", observe=["x","y"])
        self.assertEqual(result["witness"]["before"], [[True,True],[False,True]])
        self.assertEqual([p["edges"] for p in result["paths"]], [["a","f"],["b","f"]])
        self.assertEqual([p["assumptions"] for p in result["paths"]], [{"y":True}]*2)
        self.assertEqual(result["covered"],["f"])
        self.assertFalse(result["summary"]["executed"])
        m["edges"][1]["set"] = {}
        self.assertIn([None],generate_paths(m,target="f",observe=["x"])["witness"]["before"])

    def test_quotas_and_projection_do_not_imply_exhaustion(self):
        m = example()
        partial = generate_paths(m,target="f",observe=["x"],max_paths=1)
        self.assertEqual(partial["stopped"],["max_paths"])
        self.assertEqual(partial["witness"]["omitted"],1)
        grouped = generate_paths(m,target="f",observe=["y"],max_paths=1)
        self.assertEqual(grouped["stopped"],[])
        self.assertEqual(grouped["witness"]["before"],[[True]])
        limited = generate_paths(m,target="f",max_steps=1)
        self.assertEqual(limited["uncovered"][0]["code"],"max_steps")
        clock = iter([0,2])
        timeout = generate_paths(m,target="f",clock=lambda:next(clock))
        self.assertEqual(timeout["stopped"],["time_ms"])
        m["initial"]["y"]=False
        blocked = generate_paths(m,target="f",observe=["x"])
        self.assertEqual(blocked["uncovered"][0]["code"],"guard")
        self.assertFalse(blocked["witness"]["before"])

    def test_generated_small_graphs(self):
        rng = random.Random(213041)
        for _ in range(120):
            def flags():
                return {v:bool(rng.randrange(2)) for v in "xy" if rng.randrange(3)==0}
            initial = {v:rng.choice([True, False, None]) for v in "xy"}
            rows = [edge(str(i), rng.choice("ABC"), rng.choice("ABC"), guard=flags(), set=flags())
                    for i in range(9)]
            rows.append(edge("goal",rng.choice("ABC"),rng.choice("ABCZ"),guard=flags(),set=flags()))
            m = graph(rows,initial=initial)
            limit = rng.randrange(1,9)
            result = generate_paths(m,target="goal",observe=["x","y"],max_steps=limit)
            actual = {tuple(v):len(r["edges"]) for v,r in
                      zip(result["witness"]["before"],result["paths"],strict=True)}
            self.assertEqual(actual,oracle(m,limit))

    def test_reject_bad_target(self):
        for options in [dict(pairs=True,target="f"),dict(pairs=True,focus={"a"}),
                        dict(target="f",focus=set()),dict(target="none"),
                        dict(observe=["x"]),dict(target="f",observe="x"),
                        dict(target="f",observe=["x","x"]),dict(target="f",observe=["bad"])]:
            with self.assertRaises(ValueError):
                generate_paths(example(),**options)

    def test_signals(self):
        for data, expected in [({}, "source"), ({"direct":True,"cross_module":True},"direct"),
                               ({"recovery":True},"source"), ({"reliable":True},"direct"),
                               ({"reliable":True,"recovery":True,"bounded":True},"local"),
                               ({"reliable":True,"recovery":True},"deep"),
                               ({"reliable":True,"multi_guard":True,"bounded":True},"deep"),
                               ({"reliable":True,"cross_module":True,"bounded":True},"deep")]:
            self.assertEqual(route(data),expected)
        for bad in [1,{"direct":"false"},{"direct":1},{"typo":True}]:
            with self.assertRaises(ValueError):
                route(bad)


class Commands(unittest.TestCase):
    def cli(self, action, data, *args, ok=True):
        with tempfile.TemporaryDirectory(prefix="路径 试验") as tmp:
            r = subprocess.run([sys.executable,"-B","-X","utf8",CLI,action,"-",*args],cwd=tmp,
                               input=json.dumps(data),capture_output=True,encoding="utf8",timeout=10)
            self.assertEqual(list(Path(tmp).iterdir()),[])
        self.assertEqual(r.returncode,0 if ok else 2,r.stderr)
        return json.loads(r.stdout) if ok else None

    def test_actual_commands_and_mismatch(self):
        m = example()
        args = ("--target","f","--observe","x","--observe","y")
        wanted = generate_paths(m,target="f",observe=["x","y"])
        for mode, restore in [("--packed",unpack_paths),("--brief",restore_brief)]:
            full = self.cli("paths",m,mode,"--known-model","wrong",*args)
            self.assertEqual(full["model"],m)
            self.assertEqual(full["witness"],wanted["witness"])
            payload = self.cli("paths",m,mode,"--known-model",digest(m)[:16],*args)
            self.assertEqual(restore(m,payload),wanted)
        self.assertEqual(self.cli("paths",m,"--compact",*args)["witness"],wanted["witness"])
        self.assertEqual(self.cli("route",{"direct":True}),{"route":"direct"})
        paired = self.cli("paths",m,"--pairs","--packed")
        self.assertEqual(unpack_paths(m,paired)["pairs"]["covered"],2)

    def test_modes_reject_misuse(self):
        for command, args in [("model",["--pairs"]),("impact",["--target","f"]),("grade",["--brief"]),
                              ("paths",["--observe","x"]),("paths",["--pairs","--target","f"]),
                              ("paths",["--packed","--brief"]),("route",["--max-steps","5"])]:
            self.cli(command,example(),*args,ok=False)
