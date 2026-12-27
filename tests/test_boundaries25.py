"""第二轮复核的验收、搜索与长文边界。"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[1]
P=ROOT/"structured-review"
sys.path.insert(0,str(P/"scripts"))
from ledger import advance
from path_policy import section
from paths import generate_paths
from review import _auto
from source_model import parse_source


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.req=json.loads((P/"templates/round.json").read_bytes())
        self.snap=dict(paths=self.req["paths"],files={"spec.md":"a"*64},token=self.req["token"])
        self.req.update(phase="acceptance")

    def test_reclassify(self):
        finding=dict(self.req["findings"][0],source="漏检")
        change=dict(action="reclassify",id="F-001",reason="核实影响",evidence="分支核对",finding=finding)
        self.req["events"]=[change,dict(change,finding=self.req["findings"][0])]
        with self.assertRaisesRegex(ValueError,"首轮"):
            advance({},self.req,self.snap)
        finding.update(source="首轮")
        self.assertEqual(advance({},self.req,self.snap)["issues"][0]["source"],"首轮")

    def test_empty_runtime(self):
        self.req["findings"]=[]
        for mode in ("foreground","runtime"):
            c=dict(self.req["checks"][0],observed=mode,method=mode,result="pass",evidence="出现重试入口")
            c.pop("environment",None)
            self.req["checks"]=[c]
            with self.assertRaisesRegex(ValueError,"环境"):
                advance({},self.req,self.snap)
            c.update(environment="客户端 v3")
            self.assertEqual(advance({},self.req,self.snap)["verdict"],"通过")
            for word in ("通过。"," PASS ","OK","成功"):
                c.update(evidence=word)
                with self.assertRaisesRegex(ValueError,"pending"):
                    advance({},self.req,self.snap)
            c.update(result="pending",evidence="尚未复核")
            self.assertEqual(advance({},self.req,self.snap)["verdict"],"待验证")


class Priority(unittest.TestCase):
    def test_user_projection_before_automatic(self):
        model=parse_source("初值x0y0。A·默认0→1。B·附加0→1，y置位。C·关键0→1，x置位。D·确认1→9。")
        req=SimpleNamespace(target="D",observe=["x"],limits=dict(max_paths=2))
        auto=_auto(model,dict(reliable=True),req)
        manual=generate_paths(model,target="D",observe=["x"],max_paths=2)
        self.assertEqual([p["edges"] for p in manual["paths"]],[["A","D"],["C","D"]])
        self.assertEqual([p["edges"] for p in auto["paths"]],[["A","D"],["C","D"]])
        self.assertEqual(auto["witness"]["omitted"],1)
        self.assertEqual(auto["stopped"],["max_paths"])
        req.limits["max_paths"]=3
        self.assertEqual(_auto(model,dict(reliable=True),req)["witness"]["before"],
                         [[False,False],[False,True],[True,False]])


class Tutorial(unittest.TestCase):
    def test_skip_outer_fences(self):
        block="```review:提交\n原文\n```"
        for fence in ("````","~~~","   ~~~~~"):
            sample=fence+"md\n"+block+"\n"+fence
            with self.assertRaises(ValueError):
                section(sample,"提交")
            self.assertEqual(section(sample+"\n"+block,"提交"),("原文",{"section":["提交",7,7]}))

    def test_no_silent_fallback(self):
        raw="```review:提交\n内容"
        for text in (raw,raw+"\n```\n"+raw,raw+"\n````","~~~\n"+raw+"\n```"):
            with self.assertRaises(ValueError):
                section(text,"提交")
