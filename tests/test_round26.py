"""第三轮反例先行。"""
from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest

P=Path(__file__).resolve().parents[1]/"structured-review"
sys.path.insert(0,str(P/"scripts"))
from ledger import advance
from receipt import Receipt
from source_model import parse_source
from paths import generate_paths
from review import _auto


class Recheck(unittest.TestCase):
    def setUp(self):
        self.req=json.loads((P/"templates/round.json").read_bytes())
        self.snap=dict(paths=self.req["paths"],files={"spec.md":"a"*64},token=self.req["token"])
        self.prior=advance({},self.req,self.snap)

    def test_downgrade(self):
        f=dict(self.req["findings"][0],level="P3",blocking=False)
        event=dict(id="F-001",action="reclassify",reason="重新评估",evidence=f["evidence"],finding=f)
        req=dict(self.req,phase="regression",revision=1,findings=[],events=[event],
                 checks=[dict(self.req["checks"][0],result="pass",evidence="已见按钮")])
        for old in (f["evidence"],self.req["checks"][0]["evidence"]):
            event["evidence"]=old+" "
            with self.assertRaisesRegex(ValueError,"新证据"):
                advance(self.prior,req,self.snap)
        event["evidence"]="本轮核到同权限重试入口，仅标签名有误"
        self.assertEqual(advance(self.prior,req,self.snap)["issues"][0]["level"],"P3")

    def test_placeholder(self):
        req=dict(self.req,phase="acceptance",findings=[])
        for env,proof in (("未记录","出现按钮"),("本地版","测试通过"),(" N/A ","回放可见")):
            req["checks"]=[dict(self.req["checks"][0],method="runtime",observed="runtime",
                                result="pass",environment=env,evidence=proof)]
            with self.assertRaisesRegex(ValueError,"pending"):
                advance({},req,self.snap)

    def test_incomplete(self):
        for items in (None,[{}],[*self.prior["issues"],{}]):
            r=Receipt("incomplete",0)
            r.append(dict(self.prior,issues=items))
            view=r.view(False)
            known=["F-001"] if items and len(items)>1 else None
            self.assertEqual(view["issue_ids"],known)
            self.assertEqual(view["blocking_issues"],known)
            self.assertEqual(view["delta"][0]["blocking_issues"],known)
            self.assertIsNone(view["pending_issues"])
            self.assertIsNone(view["verdict"])
        r=Receipt("original")
        r.append(self.prior)
        self.assertEqual(r.view(False)["pending_issues"],[])

    def test_both_caps(self):
        model=parse_source("初值x0y0z0p0。A·甲0→1。B·乙1→2。C·丙2→3。D·丁3→4。E·戊4→5。F·复位5→0，p置位。G·解锁5→0要求p=1，x置位。H·左0→0，y置位。I·右0→0，z置位。T·确认0→9。")
        req=SimpleNamespace(target="T",observe=["x"],limits=dict(max_steps=24,max_paths=2))
        p=_auto(model,dict(reliable=True),req)
        self.assertEqual([v[0] for v in p["witness"]["before"]],[False,True])
        self.assertEqual(p["stopped"],["max_paths"])
        self.assertEqual(len(p["paths"][1]["edges"]),13)

    def test_normal_clipped(self):
        m=parse_source("初值x0。A·重试0→0。B·完成0→9。")
        req=SimpleNamespace(target=None,observe=[],limits=dict(max_steps=1))
        self.assertEqual(_auto(m,dict(reliable=True,explicit=True),req)["stopped"],["max_steps"])
        self.assertTrue(any(not p["terminal"] for p in generate_paths(m,max_steps=1)["paths"]))
        self.assertEqual(generate_paths(m,max_steps=1,target="A")["stopped"],[])
        self.assertEqual(generate_paths(m,max_steps=2)["stopped"],[])
