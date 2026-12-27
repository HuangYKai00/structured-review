"""只读建模、动态预算和长文本来源。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"structured-review/scripts"))
from path_policy import choose
from source_model import parse_source
from review import run, parse_args
from paths import generate_paths

TEXT = "初值x0。A·重试0→0，x置位。B·提交0→9。"
FLAGS = dict(reliable=True, repeat=True)


class Policy(unittest.TestCase):
    def test_replay_rejects_impossible_proof(self):
        # 在实际迁移题中，P 写入 a=false 后，D 要求 a=true。
        source = ROOT/"tests/v213eval/cases.json"
        case = next(c for c in json.loads(source.read_bytes()) if c["id"]=="01")
        self.source.write_text(case["source"],"utf8")
        def replay(*chain):
            with patch("sys.argv",["review.py","replay",self.source.name,*chain]):
                return run(self.root,parse_args())
        with self.assertRaisesRegex(ValueError,"守卫"):
            replay(*"PBSDMHJSJG")
        for chain in ((), ("invalid",),("D","D")):
            with self.assertRaises(ValueError):
                replay(*chain)
        for chain,expect in (("PBG",True),("PBSJG",False)):
            out = replay(*chain)
            self.assertFalse(out["executed"])
            self.assertEqual(out["before"]["a"],False)
            self.assertEqual(out["before"]["b"],expect)

    def setUp(self):
        self.model = parse_source(TEXT)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root/"输入.md"
        self.signal = self.root/"信号.json"
        self.signal.write_text(json.dumps(FLAGS),"utf8")
        self.body = "注释\n"*8000+"\n```review:批准\n"+TEXT+"\n```\n其他"
        self.source.write_text(self.body,"utf8")

    def test_priority(self):
        for flags, mode in [
            (dict(direct=True),"direct"),
            (dict(explicit=True, direct=True),"source"),
            (dict(reliable=True, existing=True),"reuse"),
            (dict(reliable=True, recovery=True, bounded=True),"local"),
            (dict(reliable=True, cross_module=True),"deep"),
            (dict(reliable=True, multi_guard=True),"deep"),
            (dict(reliable=True, direct=True, explicit=True),"local"),
            (FLAGS,"deep"),
        ]:
            policy = choose(self.model, flags)
            self.assertEqual(policy["mode"], mode)
            self.assertEqual(policy["options"] is None,mode in ("source","direct"))
        self.assertEqual(choose(None,FLAGS)["mode"],"source")

    def test_limits(self):
        for flag in ({"repeat":1},{"unbounded":True},["cross_module"]):
            with self.assertRaises(ValueError):
                choose(self.model, flag)
        for allowed, limit in ((True,24),(False,12)):
            policy = choose(self.model, FLAGS, target="B", observe=["x"], allow_long=allowed)
            options = policy["options"]
            self.assertEqual(options["max_steps"], limit)
            result = generate_paths(self.model, **options)
            self.assertEqual(result["witness"]["before"],[[False],[True]])
            self.assertFalse(result["summary"]["executed"])
        self.assertTrue(choose(self.model, FLAGS)["options"]["pairs"])

    def invoke(self,*extras):
        args = ["review.py","paths",self.source.name,"--auto",self.signal.name,
                "--section","批准","--source-text","--brief","--target","B","--observe","x"]
        with patch("sys.argv",args+list(extras)):
            return run(self.root, parse_args())

    def test_section(self):
        from path_brief import restore_brief
        envelope = self.invoke()
        out = envelope["plan"]
        self.assertFalse(out["executed"])
        self.assertEqual(out["paths"], ["B","AB"])
        self.assertEqual(envelope["section"], ["批准",8003,8003])
        self.assertEqual(restore_brief(self.model,out)["witness"]["before"],[[False],[True]])
        self.assertNotIn("limits",self.invoke("--max-steps","24")["plan"])
        self.assertIn("max_steps", self.invoke("--max-steps","1")["plan"]["stopped"])
        self.signal.write_text('{"direct":true}',"utf8")
        self.assertEqual(self.invoke(),{"mode":"direct","executed":False})

    def test_no_fallback_or_write(self):
        for text in (TEXT,self.body*2,self.body.replace("。","？"),self.body.split("\n```\n")[0]):
            self.source.write_text(text,"utf8")
            with self.assertRaises(ValueError):
                self.invoke()
        self.assertEqual(len(list(self.root.iterdir())),2)

    def test_table(self):
        table = "入口：A\n终点：Z\n需求：R\n起点|动作|到达|需求\nA|提交|Z|R"
        self.source.write_text(self.body.replace(TEXT,table),"utf8")
        with patch("sys.argv",["review.py","model",self.source.name,"--section","批准"]):
            self.assertEqual(run(self.root,parse_args())["start"],"A")
        with patch("sys.argv",["review.py","show","case","--section","批准"]),self.assertRaises(ValueError):
            parse_args()

    def test_retry_budget(self):
        rows = json.loads((ROOT/"tests/v23eval/trial/cases.json").read_bytes())
        row = next(x for x in rows if x["kind"]=="长环")
        self.source.write_text(row["source"],"utf8")
        rule = row["rule"]
        args = ["review.py","paths",self.source.name,"--auto",self.signal.name,
                "--source-text","--brief","--target",rule[1]]
        for k in rule[3:rule.index("，"):2]:
            args.extend(["--observe",k])
        for limit in (12,24):
            with patch("sys.argv",args+["--max-steps",str(limit)]):
                out = run(self.root,parse_args())
                self.assertEqual(out.get("limits",{}).get("max_steps",12),limit)
                self.assertIn("max_steps",out["stopped"])
                self.assertFalse(out["executed"])
