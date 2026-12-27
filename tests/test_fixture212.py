"""原生 V2.1.1 反例与验证方式在隔离副本跨版续写。"""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from test_fixture211 import inventory
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"structured-review/scripts"))
from review import read_history, run
from snapshot import digest, snapshot
from argparse import Namespace
from unittest.mock import patch
from io import StringIO

SOURCE = ROOT/"tests/fixtures/v2.1.1/project"
CASE = "blocked"


def cli(root, command, req):
    args = Namespace(case=CASE, action=command, inputs=["-"])
    with patch("sys.stdin",StringIO(json.dumps(req,ensure_ascii=False))):
        return run(root,args)


class Counterexample212(unittest.TestCase):
    def test_native_211_append_and_failed_attempt(self):
        before = inventory(SOURCE)
        self.addCleanup(lambda:self.assertEqual(before,inventory(SOURCE)))
        path = Path("reviews")/CASE
        first = read_history(SOURCE,SOURCE/path,for_append=True)
        self.assertEqual((first["revision"],first["verdict"]),(1,"不通过"))
        self.assertIn("counterexample",first["checks"][0])
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()/"新版 台账"
            shutil.copytree(SOURCE,root)
            (root/"prototype.html").write_text('<button id="submit">提交</button>',encoding="utf8")
            req = dict(first["request"],phase="regression",revision=1,findings=[],
                       token=snapshot(root,first["snapshot"]["paths"])["token"])
            check = dict(first["checks"][0],observed="foreground",result="pass",evidence="合成回放，进入确认")
            check.pop("counterexample")
            req["checks"]=[check]
            req["events"]=[dict(id="F-001",action="fixed",evidence="恢复按钮"),
                           dict(id="F-001",action="verified",evidence=first["checks"][0]["evidence"])]
            prior = inventory(root)
            for action in ("record","preview"):
                with self.assertRaisesRegex(ValueError,"独立验证"):
                    cli(root,action,req)
                self.assertEqual(inventory(root),prior)
            req["events"][-1]["evidence"]=check["evidence"]
            preview = cli(root,"preview",req)
            self.assertEqual(inventory(root),prior)
            result = cli(root,"record",req)
            self.assertEqual(result["previous"],digest(first))
            self.assertEqual(result["issues"],preview["issues"])
            self.assertEqual(result["verdict"],"通过")
            self.assertEqual(result["issues"][0]["state"],"closed")
            self.assertEqual(result["issues"][0]["fingerprint"],first["issues"][0]["fingerprint"])
            self.assertEqual(result,read_history(root,root/path,for_append=True))
            after = inventory(root)
            self.assertEqual(json.loads(after.pop(path/"R000002.json")[0]),result)
            self.assertEqual(prior,after)
