"""组合与归因的正反对照。"""
import itertools
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from matrix import matrix
from root_audit import audit
from convergence import converge


class Plan(unittest.TestCase):
    def setUp(self):
        self.data=dict(rule="测试所有模式",axes={"a":["0","1"],"b":["0","1"],"c":["0","1"],"d":["0","1"]},
                       exclude=[dict(when={"a":"0","b":"1"},why="模式互斥")])
    def test_pairs(self):
        for n in [1,2,3,4]:
            s=matrix(dict(self.data,strength=n))
            self.assertEqual(s["legal"],12)
            def tuples(items):
                return {tuple((i,x[i]) for i in keys) for keys in itertools.combinations(range(4),n) for x in items}
            self.assertEqual(tuples([tuple(row.values()) for row in s["rows"]]),
                             tuples([x for x in itertools.product("01",repeat=4) if x[:2]!=("0","1")]))
    def test_template(self):
        r=matrix(dict(rule="姓名",axes={"主体":["招标中","待定公司"]},template="供应商：${主体}",strength="all"))
        self.assertEqual(r["samples"],["供应商：招标中","供应商：待定公司"])
        self.assertFalse(r["executed"])
    def test_paths(self):
        r=matrix(dict(self.data,flow=dict(start="队列",depth=3,edges=[["队列","撤销","队列","不增行"],["异常","重试","队列","增加一行"]])))
        self.assertEqual([len(x) for x in r["paths"]],[1,2,3])
        self.assertEqual(len(r["unreached"]),1)
    def test_bad(self):
        for d in [dict(axes={}),dict(strength=True),dict(template="$a"),dict(exclude=[dict(when={},why="")]),
                  dict(axes={"q":list(map(str,range(257))),"z":list(map(str,range(256)))}),dict(flow={})]:
            with self.assertRaises(ValueError):matrix(dict(self.data,**d))


class Rules(unittest.TestCase):
    def setUp(self):
        exp=dict(scope="合同",groups={"主体":dict(forward=["建议"],reverse=["建议"],history=[],probes=["待定","评标","招标"])},rounds=[])
        self.keys=converge(exp)["cases"]
        self.x=dict(experiment=exp,roots={"F1":dict(contract="主体状态识别",members=self.keys)},panels=[])
    def add(self,bad=None,attempt=None,version=None):
        rounds=self.x["experiment"]["rounds"]
        k=str(len(rounds));v=version or k
        results={x:["fail" if x==bad else "pass","观察到字段"+k+x] for x in self.keys}
        rounds.append(dict(scope="合同",version=v,review="轮"+k,trial=dict(probe="异序"+k,evidence="独立报告"+k),views={i:i+k for i in ("forward","reverse","failure","challenge")},
                           results=results,open=[],gaps=[],attempted=[attempt] if attempt else []))
        self.x["panels"].append([dict(reviewer=i,version=v,evidence=i+"证据"+k,found=([bad] if bad and i=="甲" else [])) for i in ("甲","乙")])
    def test_variants(self):
        a,b,c=[k for k in self.keys if not k.endswith("/正常")]
        self.add(a);self.add(b,a);self.add(c,b)
        d=audit(self.x)
        self.assertEqual(d["history"][-1]["stop"],["F1"])
        self.assertFalse(d["raw"][-1]["stop"])
    def test_no_attempt(self):
        for _ in range(3):self.add(self.keys[0])
        self.assertFalse(audit(self.x)["history"][-1]["stop"])
    def test_two_clean(self):
        self.add(version="v");self.add(version="v")
        self.assertEqual(audit(self.x)["history"][-1]["state"],"稳定收敛")
    def test_pending(self):
        self.add();del self.x["experiment"]["rounds"][0]["results"][self.keys[0]]
        self.assertEqual(audit(self.x)["history"][-1]["state"],"待验证")
    def test_ownership(self):
        self.add()
        self.x["roots"]["F2"]=dict(contract="第二个根因",members=self.keys[:1])
        with self.assertRaises(ValueError):audit(self.x)
    def test_independence(self):
        self.add()
        for mod in [dict(version="漂移"),dict(reviewer="甲"),dict(evidence="甲证据0"),dict(found=[self.keys[0]])]:
            x=json.loads(json.dumps(self.x))
            x["panels"][0][1].update(mod)
            with self.assertRaises(ValueError):audit(x)
    def test_reused_reports(self):
        self.add(version="v");self.add(version="v")
        self.x["panels"][1]=self.x["panels"][0][::-1]
        with self.assertRaises(ValueError):audit(self.x)
    def test_separate(self):
        self.x["roots"]={str(i):dict(contract="独立规则"+k,members=[k]) for i,k in enumerate(self.keys)}
        a,b,c=self.keys[:3]
        self.add(a);self.add(b,a);self.add(c,b)
        self.assertFalse(audit(self.x)["history"][-1]["stop"])

if __name__=="__main__":unittest.main()
