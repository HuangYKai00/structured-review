"""末轮实测验收与搜索停止信号。"""
from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

P=Path(__file__).resolve().parents[1]/"structured-review"
sys.path.insert(0,str(P/"scripts"))
from ledger import advance
from round_checks import check_matrix
from review import _auto
from paths import generate_paths
from path_brief import brief_paths,restore_brief
from source_model import parse_source


class Acceptance27(unittest.TestCase):
    def test_failure_proof(self):
        req=json.loads((P/"templates/round.json").read_bytes())
        req.update(phase="acceptance",findings=[])
        snap=dict(paths=req["paths"],files={"spec.md":"a"*64},token=req["token"])
        c=req["checks"][0]
        for method in ("runtime","foreground"):
            c.update(observed=method,method=method,result="fail",evidence="失败")
            c.pop("environment",None)
            check_matrix([c],archived=True)
            with self.assertRaisesRegex(ValueError,"pending"):
                advance({},req,snap)
            c.update(environment="本机测试版1")
            with self.assertRaisesRegex(ValueError,"pending"):
                advance({},req,snap)
            c.update(evidence="断网后仅出现关闭，无重试")
            self.assertEqual(advance({},req,snap)["verdict"],"不通过")
            c.update(result="pending",evidence="环境未知")
            self.assertEqual(advance({},req,snap)["verdict"],"待验证")
        c.update(observed="static",result="fail",counterexample="错误分支无任何重试边")
        self.assertEqual(advance({},req,snap)["verdict"],"不通过")

    def test_timeout_fallback(self):
        from test_adaptive24 import chain
        model=chain(12)
        req=SimpleNamespace(target=None,observe=[],limits={"max_steps":24})
        with patch("review.generate_paths",side_effect=[
            generate_paths(model,pairs=True),{"stopped":["time_ms"]}]):
            p=_auto(model,dict(reliable=True,repeat=True),req)
        self.assertEqual(p["stopped"],["max_steps","time_ms"])
        self.assertEqual(p["pairs"]["truncated"],p["stopped"])
        self.assertEqual(restore_brief(model,brief_paths(model,p)),p)
        req.target="11"
        with patch("time.monotonic",side_effect=[1,3]):
            p=_auto(chain(14),dict(reliable=True),SimpleNamespace(
                target="13",observe=[],limits=req.limits))
        self.assertIn("time_ms",p["stopped"])

    def test_shortcut_and_longer_exit(self):
        from test_adaptive24 import chain
        model=chain(13)
        model["edges"][0]["to"]="13"
        for deep in (False,True):
            flags=dict(reliable=True,explicit=True,repeat=deep)
            req=SimpleNamespace(target=None,observe=[],limits=dict(max_steps=24,max_paths=1))
            p=_auto(model,flags,req)
            self.assertTrue(p["paths"][0]["terminal"])
            self.assertEqual(len(p["paths"][0]["edges"]),13)
            self.assertEqual(p["stopped"],["max_paths"])
            req.limits["time_ms"]=1000
            self.assertEqual(p,_auto(model,flags,req))

    def test_raise_requires_new_proof(self):
        req=json.loads((P/"templates/round.json").read_bytes())
        snap=dict(paths=req["paths"],files={"spec.md":"a"*64},token=req["token"])
        f=req["findings"][0]
        f.update(level="P2")
        prior=advance({},req,snap)
        change=dict(id="F-001",action="reclassify",reason="阻断主任务",
                    finding=dict(f,level="P1"),evidence=f["evidence"])
        req.update(phase="regression",revision=1,findings=[],events=[change])
        with self.assertRaisesRegex(ValueError,"新证据"):
            advance(prior,req,snap)
        change["evidence"]="新核实备用入口也跳到同一错误页"
        self.assertEqual(advance(prior,req,snap)["issues"][0]["level"],"P1")

    def test_e3_placeholders(self):
        from severity import classify
        from validate import validate_finding
        f=json.loads((P/"templates/round.json").read_bytes())["findings"][0]
        actual=dict(origin="provided",environment="测试版甲",steps="上传错误文件",result="只能关闭页面")
        for key,value in (("environment","未记录"),("steps"," N/A "),("result","失败！")):
            proof=dict(actual,**{key:value})
            with self.assertRaisesRegex(ValueError,"E3"):
                validate_finding(dict(f,grade="E3",reproduction=proof))
            with self.assertRaisesRegex(ValueError,"E3"):
                classify(dict(impact="local",grade="E3",reproduction=proof,required_failed=True,evidence="记录甲"))
        validate_finding(dict(f,grade="E3",reproduction=actual))

    def test_static_and_event_conclusions(self):
        from lifecycle import check_event
        req=json.loads((P/"templates/round.json").read_bytes())
        snap=dict(paths=req["paths"],files={"spec.md":"a"*64},token=req["token"])
        for action in ("verified","reclassify","reopen"):
            e=dict(id="F-001",action=action,evidence="通过")
            if action!="verified":
                e["reason"]="更正"
            if action=="reclassify":
                e["finding"]=req["findings"][0]
            self.assertEqual(check_event(e,archived=True),action)
            with self.subTest(action=action), self.assertRaisesRegex(ValueError,"证据"):
                check_event(e)
        prior=advance({},req,snap)
        old=req["checks"][0]
        check=dict(old,result="pass",rechecked="未记录")
        with self.subTest(field="rechecked"),self.assertRaisesRegex(ValueError,"重验"):
            advance(prior,dict(req,phase="regression",revision=1,checks=[check],findings=[]),snap)
        for value in ("pass","fail"):
            empty=dict(old,result=value,evidence="未记录")
            check_matrix([empty],archived=True)
            with self.subTest(static=value),self.assertRaisesRegex(ValueError,"pending"):
                advance({},dict(req,phase="acceptance",checks=[empty],findings=[]),snap)
