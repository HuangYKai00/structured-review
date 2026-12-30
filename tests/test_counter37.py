"""检查可调用的业务适配器及两版记录。"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]/"structured-review/scripts"
sys.path.insert(0,str(SCRIPTS))
from counter_run import exercise, counter_check, receipt


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.spec=dict(seed=dict(n=2),axes=[dict(field="n",values=[0,4])],limit=32)
        self.calls=[]
        self.old=self.run_one("v1",lambda n:0<=n<=4)
        self.new=self.run_one("v2",lambda n:1<=n<4)

    def run_one(self, version, func):
        def actual(c):
            self.calls.append(c["n"])
            return func(c["n"])
        return exercise(self.spec,version,"数量范围一至四",lambda c:1<=c["n"]<=4,actual)

    def test_executes(self):
        self.assertEqual(len(self.calls),2*len(self.old["rows"]))
        self.assertEqual(set(self.calls),{-1,0,1,2,3,4,5})
        r=counter_check(dict(before=self.old,after=self.new))
        self.assertTrue(r["complete"])
        self.assertFalse(r["clean"])
        self.assertEqual(r["repaired"],["C001"])
        self.assertEqual(r["regressed"],["C002"])

    def test_clean(self):
        good=self.run_one("v3",lambda n:n in range(1,5))
        self.assertTrue(counter_check(dict(before=self.old,after=good))["clean"])

    def test_exception(self):
        bad=self.run_one("v4",lambda n:1/n>0)
        r=counter_check(dict(before=bad))
        self.assertFalse(r["complete"])
        self.assertEqual(r["errors"],["C001"])

    def test_truncated(self):
        self.spec["limit"]=2
        r=counter_check(dict(before=self.run_one("b",lambda n:n>0)))
        self.assertFalse(r["clean"])
        self.assertTrue(r["omitted"])

    def test_bad_seed(self):
        self.assertFalse(counter_check(dict(before=self.run_one("b",lambda n:False)))["complete"])

    def test_hash(self):
        self.old["rows"]["C000"]["actual"]=False
        with self.assertRaises(ValueError):
            counter_check(dict(before=self.old))

    def test_altered_rows(self):
        for edit in (lambda r:r.pop("C001"),lambda r:r["C001"].update(input={"n":True}),
                     lambda r:r["C001"].update(status="pass")):
            rows=copy.deepcopy(self.old["rows"])
            edit(rows)
            with self.assertRaises(ValueError):
                counter_check(dict(before=receipt(self.spec,"a","规则一",rows)))

    def test_changed_expectation(self):
        bad=exercise(self.spec,"b",self.old["basis"],lambda c:False,lambda c:False)
        with self.assertRaises(ValueError):
            counter_check(dict(before=self.old,after=bad))

    def test_same_version(self):
        with self.assertRaises(ValueError):
            counter_check(dict(before=self.old,after=self.old))

    def test_different_input(self):
        self.spec["seed"]["n"]=3
        with self.assertRaises(ValueError):
            counter_check(dict(before=self.old,after=self.run_one("b",lambda n:True)))

    def test_mutation(self):
        row=exercise(self.spec,"b","数量",lambda c:c.pop("n"),lambda c:c["n"])
        self.assertTrue(counter_check(dict(before=row))["clean"])

    def test_cli(self):
        p=subprocess.run([sys.executable,"-B","-X","utf8",str(SCRIPTS/"review.py"),"counter-check","-"],
            input=json.dumps(dict(before=self.old,after=self.new)),capture_output=True,text=True,encoding="utf8",check=True)
        self.assertEqual(json.loads(p.stdout)["regressed"],["C002"])
