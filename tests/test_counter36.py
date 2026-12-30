"""生成及复核使用内存业务函数。"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]/"structured-review"
sys.path.insert(0, str(SKILL/"scripts"))
from counterexamples import counterexamples


def spec(value, values, **flags):
    return dict(seed={"x":value},axes=[dict(field="x", values=values, **flags)],limit=100)


class CounterTests(unittest.TestCase):
    def setUp(self):
        example=(SKILL/"references/counterexamples.md").read_text("utf8").split("```json")[1]
        self.data=json.loads(example.split("```")[0])
        self.out=counterexamples(self.data)
        self.obs={}
        self.data["run"]=dict(plan=self.out["plan"],old="a",new="b",observations=self.obs)

    def add(self, key, expected, before, after):
        self.obs[key]=dict(reached=True,basis="批准条件第2条",expected=expected,before=before,
                           after=after,evidence="轨迹-"+key)

    def test_counterexample_crosses_word(self):
        import re
        inputs={k:c["input"] for k,c in self.out["cases"].items()}
        ids={x["说明"]:k for k,x in inputs.items() if not x["有段落"]}
        for text in ("统一名称","统一组织","五人","四成"):
            self.add(ids[text],text in ("统一名称","统一组织"),True,not re.search("[一五][名组人]",text))
        result=counterexamples(self.data)
        self.assertEqual(result["results"][ids["五人"]],"修复")
        self.assertEqual(result["results"][ids["四成"]],"原有失败")
        self.assertEqual(result["results"][ids["统一名称"]],"疑似回归")
        self.assertEqual(set(result["investigate"][:2]),{ids["统一名称"],ids["统一组织"]})
        self.assertFalse(result["executed"])

    def test_cli(self):
        self.data.pop("run")
        p=subprocess.run([sys.executable,"-B","-X","utf8",str(SKILL/"scripts/review.py"),"counter","-"],
                         input=json.dumps(self.data),text=True,encoding="utf8",capture_output=True,check=True)
        self.assertEqual(json.loads(p.stdout),self.out)

    def test_boolean_and_number(self):
        out=counterexamples(spec(True,[1,0,False,None],omit=True))
        self.assertEqual(len(out["cases"]),6)
        self.assertIn({},[c["input"] for c in out["cases"].values()])

    def test_boundaries(self):
        out=counterexamples(spec(1,[10]))
        self.assertEqual({c["input"]["x"] for c in out["cases"].values()},{0,1,2,9,10,11})

    def test_sequences(self):
        req=spec(["a","b"],[])
        out=counterexamples(req)
        values=[c["input"]["x"] for c in out["cases"].values()]
        self.assertIn(["b","a"],values)
        self.assertIn(["a","a","b"],values)
        self.assertIn(["b"],values)
        self.assertEqual(len(values),len(set(map(tuple,values))))
        values[0].clear()
        self.assertEqual(req["seed"]["x"],["a","b"])

    def test_pair_first_wave_and_truncation(self):
        req=spec(0,[4,5,6])
        req["seed"]["y"]=False
        req["axes"].append(dict(field="y",values=[]))
        full=counterexamples(req)
        req["limit"]=4
        small=counterexamples(req)
        self.assertEqual(small["cases"]["C003"]["input"],{"x":4,"y":True})
        self.assertEqual(small["omitted"],len(full["cases"])-4)

    def test_reject_bad_axes(self):
        for data in [spec(0,[],tokens=["x"]), spec("x",[]),spec([],[],omit=1),
                     spec(False,[],tokens=None),spec(0,list(range(33))),spec("a",[],tokens=[""])]:
            with self.subTest(data=data),self.assertRaises(ValueError):
                counterexamples(data)

    def test_plan_bound(self):
        self.data["seed"]["说明"]="别的"
        with self.assertRaises(ValueError):
            counterexamples(self.data)

    def test_evidence_reuse(self):
        for k in ["C000","C001"]:
            self.add(k,True,True,1)
        self.obs["C001"]["evidence"]=self.obs["C000"]["evidence"]
        with self.assertRaises(ValueError):
            counterexamples(self.data)

    def test_preserve_types_and_gaps(self):
        self.add("C000",True,True,1)
        self.add("C001",1,0,2)
        self.add("C002",None,None,None)
        self.obs["C002"]["reached"]=False
        results=counterexamples(self.data)["results"]
        self.assertEqual([results[f"C{i:03}"] for i in range(4)],
                         ["疑似回归","仍失败且行为改变","未触达","未测"])

    def test_same_version(self):
        self.data["run"]["new"]="a"
        with self.assertRaises(ValueError):
            counterexamples(self.data)

    def test_unknown_id(self):
        self.add("unknown",0,1,1)
        with self.assertRaises(ValueError):
            counterexamples(self.data)
