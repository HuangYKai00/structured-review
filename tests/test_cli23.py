"""以入口方式回放只读查询、错误隔离和建模分流，核实按需加载的实际行为。"""
from contextlib import chdir, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"structured-review/scripts"),str(ROOT/"tools")]
import compat23
import review


class InProcess(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()/"复验"
        shutil.copytree(ROOT/"tests/fixtures/v2.2.0/project", self.root)
        self.case = "sourceprint"

    def invoke(self,*args,source=None):
        with chdir(self.root), redirect_stdout(StringIO()) as out, patch("sys.stdin",StringIO(json.dumps(source))), \
                patch("sys.argv",["review.py",*args]):
            review.main()
        return out.getvalue()

    def test_read_only_views(self):
        before = compat23.inventory(self.root)
        for action in ("issues","issue","summary","changes","pending","receipt","retrospective","patterns"):
            flags = ["F-001"] if action=="issue" else []
            view = json.loads(self.invoke(action,self.case,*flags))
            self.assertTrue(view)
        self.assertIn("AC2",self.invoke("flow",self.case))
        self.assertIn("<html",self.invoke("html",self.case))
        self.assertIn("F-001",self.invoke("report",self.case))
        with self.assertRaises(ValueError):
            self.invoke("issue",self.case,"F-999")
        self.assertEqual(before,compat23.inventory(self.root))

    def test_sparse_recovery(self):
        target = self.root/"reviews"/self.case/"R000002.json"
        row = json.loads(target.read_bytes())
        for key in ("checksum","stats"):
            del row[key]
        row["checksum"] = review.digest(row)
        target.write_text(json.dumps(row),"utf8")
        self.assertIn("旧台账",self.invoke("report",self.case))
        self.assertIn("unavailable",json.loads(self.invoke("issue",self.case,"F-001")))
        self.assertIn("identities",json.loads(self.invoke("summary",self.case)))
        with self.assertRaises(ValueError):
            self.invoke("issue",self.case,"F-999")
        (self.root/".structured-review.json").write_text("{","utf8")
        self.assertEqual(json.loads(self.invoke("show",self.case)), row)
        with self.assertRaises(ValueError):
            self.invoke("report",self.case)

    def test_no_source_access_without_reason(self):
        for data,expected in [({"direct":True},"direct"),({"explicit":True},"source")]:
            out = self.invoke("paths","未授权的原文","--auto","-",source=data)
            self.assertEqual(json.loads(out),dict(mode=expected,executed=False))
        with self.assertRaises(ValueError):
            self.invoke("route","-",source={"repeat":True})
        with self.assertRaises(ValueError):
            self.invoke("paths","未读取","--auto","-",source={"reliable":"true"})

    def test_native_plan_and_legacy_route(self):
        signal = dict(reliable=True, recovery=True, bounded=True)
        self.assertEqual(json.loads(self.invoke("route","-",source=signal)),{"route":"local"})
        data = dict(impact="unknown",required_failed=False,grade="E1",evidence="缺前台实测")
        self.assertEqual(json.loads(self.invoke("grade","-",source=data))["level"],"R")
        for mode in ("--brief","--packed","--compact"):
            plan = json.loads(self.invoke("paths","flow.txt","--source-text",mode))
            self.assertTrue(plan["paths"])
        self.assertIn("edges",json.loads(self.invoke("model","flow.txt","--source-text")))
        self.assertIn("version",json.loads(self.invoke("model","flow.txt","--source-text")))
