"""测试源码线索、独立探索和双版回放。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from dimensions import dimensions
from behavior_diff import contrast, diff_check


class TestDimensions(unittest.TestCase):
    def test_static(self):
        s = dimensions("raise RuntimeError()\ndef f(a,b):\n if int(a)>-3 and settings.prec: return b", [{"a":1}])
        self.assertEqual(s["missing"],["b"])
        self.assertEqual(s["fixed"],["a"])
        self.assertIn("转换",s["families"])
        self.assertIn("环境",s["families"])
        self.assertIn(-3,s["boundaries"])
        self.assertIn("prec",s["guards"]["3"])

    def test_other(self):
        s = dimensions("function f(x) { if (x.length > 5) return true; }")
        self.assertEqual(s["mode"],"lexical")
        self.assertIn("x",s["params"])
        self.assertIn(5,s["boundaries"])

    def test_types(self):
        self.assertEqual(dimensions("pass",[{"a":True,"b":None},{"a":1}])["fixed"],[])

    def test_comprehension(self):
        self.assertIn(30,dimensions("ys=[x for x in xs if x>30]")["boundaries"])


class TestBehavior(unittest.TestCase):
    def setUp(self):
        self.input=[{"x":2}]
        self.old=lambda c:dict(ok=c["x"]<4)
        self.new=lambda c:dict(ok=c["x"]<=9)

    def run_diff(self, **changes):
        return contrast("x < 4","x <= 9",self.input,self.old,self.new,lambda c:True,**changes)

    def test_threshold(self):
        r=self.run_diff()
        self.assertIn(9,[x["input"]["x"] for x in r["rows"] if x["kind"]=="opened"])
        self.assertTrue(r["complete"])

    def test_integrity(self):
        r=self.run_diff()
        self.assertEqual(diff_check(r)["changes"],r["changes"])
        r["changes"]=[]
        with self.assertRaises(ValueError):
            diff_check(r)

    def test_closed(self):
        self.old,self.new=self.new,self.old
        self.assertIn("blocked",{x["kind"] for x in self.run_diff()["rows"]})

    def test_priority(self):
        r=self.run_diff(fresh=[{"x":2},{"x":6}],limit=1)
        self.assertEqual(r["rows"][0]["input"],{"x":6})
        self.assertTrue(r["truncated"])
        self.assertFalse(r["complete"])

    def test_effects(self):
        self.old=lambda c:dict(ok=True,writes=1)
        self.new=lambda c:dict(ok=True,writes=True)
        self.assertEqual({"changed"},{x["kind"] for x in self.run_diff()["rows"]})

    def test_isolated(self):
        self.old=lambda c:dict(ok=c.pop("x")<=9)
        self.assertEqual([],self.run_diff()["changes"])
        self.assertEqual(self.input,[dict(x=2)])

    def test_unstable(self):
        values=iter([True,False])
        self.new=lambda c:dict(ok=next(values))
        self.assertEqual(self.run_diff(limit=1)["rows"][0]["kind"],"unstable")

    def test_skip(self):
        def forbidden(c):
            self.fail("不应调用")
        self.assertFalse(contrast("x","y",self.input,self.old,forbidden,lambda c:False)["complete"])

    def test_error(self):
        self.new=lambda c:1/0
        r=self.run_diff()
        self.assertFalse(r["complete"])
        self.assertEqual([],r["changes"])

    def test_unchanged(self):
        with self.assertRaises(ValueError):
            contrast("x","x",self.input,self.old,self.new,lambda c:True)

    def test_empty(self):
        self.input=[dict(a=None)]
        self.assertFalse(self.run_diff()["complete"])

    def test_wider_string_syntax(self):
        self.input=[dict(x="123")]
        self.old=lambda c:dict(ok=c["x"].isdigit())
        self.new=lambda c:dict(ok=c["x"].replace("_","").isdigit())
        self.assertIn("1__2",[x["input"]["x"] for x in self.run_diff()["rows"] if x["kind"]=="opened"])

    def test_structures(self):
        self.input=[dict(x=[1,2],y={"a":1},z=False)]
        self.new=lambda c:dict(ok=True)
        self.old=lambda c:dict(ok=False)
        rows=[x["input"] for x in self.run_diff()["rows"]]
        self.assertTrue(any(r["y"]=={} for r in rows))
        self.assertTrue(any(r["x"]==[2,1] for r in rows))
        self.assertTrue(any(r["z"] for r in rows))
