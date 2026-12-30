"""预算分配、隔离和两代执行记录。"""
import sys
import json
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from probe_run import probe, compare, inspect_record
from behavior_diff import contrast, diff_check
from counter_run import exercise
from counterexamples import counterexamples
from dimensions import fingerprint
from snapshot import digest


def old(c):
    return {"ok": c["x"]>=1}


def new(c):
    return {"ok": c["x"]>1}


def want(c):
    return {"ok": c["x"]>=1}


def valid(c):
    return type(c.get("x"))==int


class BudgetTest(unittest.TestCase):
    def setUp(self):
        self.spec=dict(seed=dict(x=3),axes=[dict(field="x",values=[1,0])],limit=20)
        self.a="x>=1"
        self.b="x>1"

    def first(self):
        return probe(self.a,self.spec,"正数",want,old)

    def test_unified(self):
        r=self.first()
        after=compare(self.a,self.b,r["record"],want,old,new,valid,fresh=[{"x":88}])
        self.assertIn("C001",after["check"]["regressed"])
        self.assertEqual(after["counts"]["fail"],1)
        self.assertEqual({row["id"][0] for row in after["rows"]},{"C","D"})
        for raw in (r["record"],after["diff"]):
            view=inspect_record(json.loads(json.dumps(raw)))
            self.assertIsInstance(view["rows"],list)
            self.assertEqual(len(view["rows"]),sum(view["counts"].values()))

    def test_uniform_stamp(self):
        before=self.first()
        after=compare(self.a,self.b,before["record"],want,old,new,valid)
        for result in (before,after):
            self.assertEqual(result["stamp"],result["record"]["stamp"])
            self.assertEqual(result["stamp"],inspect_record(result["record"])["stamp"])
        self.assertNotEqual(after["stamp"],before["stamp"])
        self.assertEqual(after["diff"]["stamp"],inspect_record(after["diff"])["stamp"])

    def test_legacy(self):
        legacy=exercise(self.spec,fingerprint(self.a),"正数",want,old)
        r=compare(self.a,self.b,legacy,want,old,new,valid)
        self.assertEqual(r["record"]["plan"],legacy["plan"])

    def test_no_drift(self):
        for a,fn in [("bad",want),(self.a,lambda c:{"ok":False})]:
            with self.assertRaises(ValueError):
                compare(a,self.b,self.first()["record"],fn,old,new,valid)

    def test_alias(self):
        r=self.first()
        r["rows"][0]["input"]["x"]=0
        self.assertEqual(r["record"]["rows"]["C000"]["input"]["x"],3)

    def test_wide(self):
        spec=dict(seed=dict(x=1,y=1,z=1),axes=[dict(field=k,values=list(range(n))) for k,n in zip("xyz",[30,15,2])],limit=3,balance=True)
        r=counterexamples(spec)
        self.assertEqual(list(r["cases"]["C001"]["changes"]),["z"])
        self.assertGreater(r["omitted"],1)

    def test_complete_set(self):
        self.spec["seed"]["y"]=True
        self.spec["axes"].append(dict(field="y",values=[False]))
        original=counterexamples(self.spec)
        revised=counterexamples(dict(self.spec,balance=True))
        self.assertCountEqual(list(original["cases"].values()),list(revised["cases"].values()))
        self.assertEqual(revised["omitted"],0)

    def test_budget(self):
        fresh=[dict(x="bad"+str(i)) for i in range(12)]+[dict(x=120)]
        r=contrast(self.a,self.b,[dict(x=4)],old,new,valid,fresh=fresh,limit=4)
        self.assertEqual(r["attempted"],4)
        self.assertGreater(r["budget"]["skipped"],0)
        self.assertTrue(r["truncated"])
        self.assertEqual(r["budget"]["spent"],4)

    def test_fair(self):
        r=contrast("a","b",[dict(x=4,y=True)],old,new,valid,fresh=[dict(x=i) for i in range(60)],limit=3)
        self.assertEqual([row["path"] for row in r["rows"]],[[],["x"],["y"]])

    def test_few(self):
        r=contrast("a","b",[dict(x=i,y=True) for i in range(10)],old,new,valid,limit=1)
        self.assertEqual(r["rows"][0]["path"],["y"])

    def test_deep(self):
        sample=dict(package={"rows":[9]})
        f=lambda c:"rows" in c["package"] and len(c["package"]["rows"])==1
        r=contrast("a","b",[sample],lambda c:{"ok":True},lambda c:{"ok":False},f,limit=2)
        self.assertEqual(r["attempted"],2)
        self.assertIn(["package","rows",0],[x["path"] for x in r["rows"]])
        self.assertEqual(sample,dict(package={"rows":[9]}))

    def test_skip_cap(self):
        calls=[]
        r=contrast("a","b",[dict(x=2)],old,new,lambda c:False,fresh=[dict(x=i) for i in range(300)],limit=1)
        self.assertEqual(r["budget"]["scanned"],128)
        self.assertFalse(r["complete"])
        self.assertEqual(r["attempted"],0)

    def test_repeatable(self):
        def go():
            return contrast("a","b",[dict(x=2)],old,new,valid,fresh=[dict(x=2),dict(x=1)]*3)
        self.assertEqual(go(),go())
        self.assertEqual(len({row["input"]["x"] for row in go()["rows"]}),len(go()["rows"]))

    def test_bad_budget(self):
        r=contrast("a","b",[dict(x=2)],old,new,valid)
        r["budget"]["spent"]+=1
        del r["stamp"]
        r["stamp"]=digest(r)
        with self.assertRaises(ValueError):
            diff_check(r)

    def test_feedback(self):
        r=contrast("a","b",[dict(x=2,y=2,z=3,q=4)],old,new,valid,limit=5)
        self.assertEqual(r["rows"][3]["path"],["x"])
        self.assertIn(["q"],[a["path"] for a in r["rows"]])
