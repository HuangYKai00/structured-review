"""V2.3.1 新输入从严，历史原样读取。"""
from pathlib import Path
from argparse import Namespace
import json
import shutil
import sys
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'structured-review/scripts'))
from review import run, read_history
from receipt import Receipt
from validate import fingerprint


def event(action, evidence, **kw):
    return dict(action=action, evidence=evidence, id="F-001", **kw)


class Evidence24(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "副本"
        shutil.copytree(ROOT / "tests/v24eval/origin", self.root)
        self.folder = self.root / "reviews/latepass"
        self.rows = []
        last = read_history(self.root, self.folder, self.rows)
        self.old, self.previous_failure = [r["checks"][0]["evidence"] for r in self.rows]
        self.finding = last["request"]["findings"][0]
        self.check = dict(last["checks"][0], result="pass", evidence="核对新守卫")
        self.events = [event("fixed","修复提交"), event("verified","重新运行阻止未复核")]
        self.req = dict(last["request"], revision=2, phase="acceptance", events=self.events,
                        findings=[], checks=[self.check])

    def invoke(self, action="preview", case="latepass"):
        with patch("sys.stdin", StringIO(json.dumps(self.req))):
            return run(self.root, Namespace(action=action, case=case, inputs=["-"]))

    def reject(self, message):
        for action in ("preview", "record"):
            with self.assertRaisesRegex(ValueError, message):
                self.invoke(action)
        self.assertEqual(len(list(self.folder.glob("R*.json"))), 2)

    def test_old_pass(self):
        self.events[1]["evidence"] = self.old
        self.reject("独立")

    def test_old_pass_whitespace(self):
        self.events[1]["evidence"] = self.old + "   "
        self.reject("独立")

    def test_self_reference(self):
        self.check.update(evidence=self.old, rechecked=self.old)
        self.reject("照抄")

    def test_copy_failure(self):
        self.check.update(evidence=self.previous_failure, rechecked=self.previous_failure)
        self.reject("照抄")

    def test_swap(self):
        self.check.update(evidence=self.old, rechecked=self.previous_failure)
        self.reject("照抄")

    def test_copy_issue(self):
        self.check.update(evidence=self.previous_failure, rechecked=self.finding["evidence"])
        self.reject("照抄")

    def test_old_failure(self):
        self.events[1]["evidence"] = self.previous_failure
        self.reject("独立")

    def test_late_reopen(self):
        self.events.append(event("reopen",self.old, reason="复发"))
        self.reject("新证据")

    def test_new_proof(self):
        self.assertEqual(self.invoke("record")["verdict"],"通过")
        self.assertEqual(read_history(self.root,self.folder)["issues"][0]["state"],"closed")

    def test_explained(self):
        self.check.update(evidence=self.old, rechecked="本版再次运行，材料仍适用")
        self.assertEqual(self.invoke()["verdict"],"通过")

    def test_same_pass(self):
        self.req.update(phase="initial",restart_authorization="申请独立复审",events=[])
        self.invoke("record")
        self.req.update(phase="acceptance",revision=3,events=self.events)
        self.assertEqual(self.invoke()["verdict"],"通过")

    def test_same_round_failure(self):
        self.check.update(result="fail")
        self.events[1]["evidence"] = self.check["evidence"]
        self.reject("独立")

    def test_misclassification(self):
        self.req.update(revision=0,findings=[self.finding],events=[])
        for origin in ("漏检","回归","复发","待定","需求变化"):
            self.finding.update(source=origin)
            with self.subTest(origin=origin),self.assertRaisesRegex(ValueError,"首轮"):
                self.invoke(case="独立")
        self.assertFalse((self.root/"reviews/独立").exists())

    def test_initial(self):
        self.finding.update(source="首轮")
        self.req.update(revision=0,findings=[self.finding],events=[])
        self.assertTrue(self.invoke(case="独立")["standalone_acceptance"])

    def test_default_observed(self):
        del self.check["observed"]
        row=self.invoke()
        self.assertEqual(row["checks"][0]["observed"],"static")
        self.assertNotIn("observed",row["request"]["checks"][0])

    def test_pending(self):
        del self.check["observed"]
        self.check.update(result="pending")
        self.assertNotIn("observed",self.invoke()["checks"][0])

    def test_identity(self):
        self.assertEqual(fingerprint(self.finding),fingerprint(dict(self.finding,evidence="本轮实测",source="首轮")))

    def fragment(self,index):
        row=self.rows[index]
        row["checks"].append(dict(id="AC2",required=True))
        r=Receipt("latepass")
        r.append(row)
        return r.view(False)

    def test_unknown(self):
        view=self.fragment(0)
        for key in ("required_failures","failed_checks","pending_checks","verdict"):
            self.assertIsNone(view[key])
        self.assertFalse(view["no_required_checks"])

    def test_retain_failure(self):
        self.assertEqual(self.fragment(1)["required_failures"],["AC1"])

    def test_legacy_verdict(self):
        self.assertEqual(self.fragment(0)["original_verdict"],"通过")
