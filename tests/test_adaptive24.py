"""自动模式按依赖扩展观察，步数不足与真实死路分别处理。"""
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"structured-review/scripts"))
from model_schema import normalize
from source_model import parse_source
from path_brief import brief_paths, restore_brief
from paths import generate_paths
import review


def chain(n, terminal=True):
    edges = [(0,0,"A")] + [(i,i+1,str(i)) for i in range(n)]
    return normalize(dict(version=2, start="0", states=list(map(str,range(n+1))),
                          terminals=[str(n)] if terminal else [], requirements=["R"],
                          edges=[{"id":k,"from":str(a),"to":str(b),"action":"下一步"} for a,b,k in edges]))


def auto(model, target=None, observe=(), **limits):
    args = SimpleNamespace(limits=limits, target=target, observe=observe)
    return review._auto(model, dict(reliable=True, repeat=True), args)


class Adaptive(unittest.TestCase):
    def setUp(self):
        self.model = parse_source("初值x0y0z0。A·导入0→1，x置位。B·新建0→1。C·验收1→2要求y=0。D·退出2→9，z置位。")

    def test_complete_scope(self):
        for watch in ([],["y"],["y","x"]):
            result = auto(self.model,"C",watch)
            scope = result["witness"]["observe"]
            self.assertEqual(scope[:len(watch)],watch)
            self.assertEqual(set(scope),{"x","y"})
            self.assertEqual(len(result["paths"]),2)
            self.assertEqual(result, restore_brief(self.model,brief_paths(self.model,result)))
            self.assertFalse(result["stopped"])
        for watch in (["invalid"],["y","y"]):
            with self.assertRaises(ValueError):
                auto(self.model,"C",watch)
        manual = generate_paths(self.model,target="C",observe=["y"])
        self.assertEqual(manual["witness"]["observe"],["y"])
        self.assertEqual(len(manual["paths"]),1)

    def test_explicit(self):
        def invoke(flags,*opts):
            args = ["review.py","paths","flow.txt","--source-text","--auto","-",*opts]
            with patch("sys.argv",args),patch("sys.stdin",StringIO(json.dumps(flags))):
                return review.run(ROOT/"tests/fixtures/v2.2.0/project",review.parse_args())
        data = dict(reliable=True)
        self.assertEqual(invoke(data,"--target","D")["witness"]["target"],"D")
        self.assertIn("pairs",invoke(data,"--pairs"))
        self.assertEqual(invoke({}, "--pairs")["mode"],"source")
        self.assertEqual(invoke(dict(data,direct=True),"--pairs")["mode"],"direct")
        self.assertIn("pairs",invoke(dict(data,direct=True,explicit=True),"--pairs"))

    def test_retry(self):
        for n in (11,12,13):
            model = chain(n)
            clipped = auto(model)
            self.assertIn("max_steps",clipped["stopped"])
            self.assertEqual(clipped["pairs"]["truncated"],clipped["stopped"])
            longer = auto(model, max_steps=24)
            self.assertEqual(longer,generate_paths(model,pairs=True,max_steps=24))
            self.assertFalse(longer["stopped"])
            self.assertTrue(all(p["terminal"] for p in longer["paths"]))
            self.assertTrue(any(p["edges"][:2]==["A","A"] for p in longer["paths"]))
        for n in (24,25):
            result = auto(chain(n), max_steps=24)
            self.assertEqual(result["stopped"],["max_steps"])
            self.assertFalse(result["summary"]["executed"])

    def test_budget(self):
        self.assertFalse(auto(chain(3,False),max_steps=24)["stopped"])
        self.assertEqual(auto(chain(3,False),max_steps=24)["limits"]["max_steps"],12)
        self.assertEqual(auto(chain(12),max_steps=24,time_ms=900)["limits"]["time_ms"],900)
        initial = auto(chain(13),max_paths=1,max_steps=12)
        self.assertIn("max_paths",initial["stopped"])
        self.assertEqual(initial["limits"]["max_steps"],12)
        small = auto(chain(13),max_paths=1,max_steps=24)
        self.assertEqual(small["stopped"],[])
        self.assertEqual(small["pairs"]["covered"],small["pairs"]["total"])
        self.assertEqual(small["limits"]["max_steps"],24)
        self.assertTrue(small["paths"][0]["terminal"])
        self.assertEqual(len(small["paths"]),1)
        with patch("time.monotonic",side_effect=[0,1.01]):
            self.assertEqual(auto(chain(13),max_steps=24)["limits"]["max_steps"],12)
