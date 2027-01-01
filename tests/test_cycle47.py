"""连续复审的反例，既核对被拒绝的路径也核对可恢复路径。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_restart32
import test_convergence29
from restart import restart
from release_review import release_review
from history_check import reconcile
from snapshot import snapshot

ENTRY = Path(__file__).resolve().parents[1]/"structured-review/scripts/review.py"


class Cycle47(unittest.TestCase):
    def setUp(self):
        fixture = test_restart32.RestartTests()
        fixture.setUp()
        self.data = fixture.data
        self.trial = test_convergence29.Convergence()
        self.trial.setUp()

    def test_wait_for_verification(self):
        c = self.trial
        c.add("v0",[0])
        for version in ("v1","v2"):
            row = c.add(version,[],[0])
            row["results"][c.keys[0]] = ["pending","环境未就绪"]
            c.add(version,[0])
            c.add(version,[0])
            self.assertEqual(bool(c.last()["stop"]),version=="v2")

    def test_restart_gap(self):
        self.data["prior"]["experiment"]["rounds"][-1]["gaps"]=["窄屏冷读"]
        self.assertFalse(restart(self.data)["ready"])
        self.data["candidate"]["rechecked"]={"窄屏冷读":{"version":"b"*64,"evidence":"宽度 360 读回原值"}}
        self.assertTrue(restart(self.data)["ready"])

    def test_release_preserves_required_cases(self):
        name=self.data["restart"]["project"]
        package=dict(version="dev",status="pass",evidence="离线包核对一致")
        entry=dict(request=self.data,register=dict(required=[],observations={}))
        req=dict(version="dev",projects=[name],package=package,evidence={name:entry})
        baseline=self.data["prior"]["experiment"]["rounds"][-1]
        baseline["regression"]=dict(version=baseline["version"],expected=["T-87"],after={"T-87":"pass"})
        a,b=self.data["candidate"]["attempt"]["experiment"]["rounds"]
        b["regression"]=dict(version=b["version"],expected=["T-87"],after={"T-87":"pass"})
        self.assertFalse(release_review(req)["ready"])
        a["regression"]=b["regression"]
        self.assertTrue(release_review(req)["ready"])

    def test_no_switch_while_waiting(self):
        c=self.trial
        c.add("v0",[0])
        c.add("v1",[],[0])["results"].pop(c.keys[0])
        c.add("v2")
        with self.assertRaisesRegex(ValueError,"补证"):
            c.last()

    def test_history_regression_and_recovery(self):
        c=self.trial
        def append(version,state,repair=False):
            row=c.add(version)
            row["attempted"]=["T-87"] if repair else []
            row["regression"]=dict(version=version,expected=["T-87"],after={"T-87":state})
            return c.last()
        append("a","pass")
        self.assertIn("T-87",append("b","fail")["open"])
        self.assertIn("T-87",append("c","skip",True)["gaps"])
        self.assertEqual(append("c","pass")["streak"],1)
        self.assertEqual(append("c","pass")["state"],"稳定收敛")

    def test_delayed_swap(self):
        c=self.trial
        c.add("v1",[0])
        c.add("v2",[1],[0])["results"].pop(c.keys[0])
        c.add("v2",[1])
        c.add("v3",[0],[1])
        self.assertEqual(c.last()["state"],"停修待决")

    def test_late_history_requires_two_complete_rounds(self):
        c=self.trial
        c.add()
        for i in (1,2):
            c.add()["regression"]=dict(version="one",expected=["旧页"],after={"旧页":"pass"})
            self.assertEqual(c.last()["streak"],i)

    def test_restarting_history_failure(self):
        for row in self.data["prior"]["experiment"]["rounds"]:
            row["regression"]=dict(version=row["version"],expected=["旧页"],after={"旧页":"fail"})
            if row["attempted"]:
                row["attempted"].append("旧页")
        with self.assertRaisesRegex(ValueError,"test_roots"):
            restart(self.data)
        self.data["restart"]["test_roots"]={"旧页":"F-1"}
        self.assertFalse(restart(self.data)["ready"])
        for row in self.data["candidate"]["attempt"]["experiment"]["rounds"]:
            row["regression"]=dict(version=row["version"],expected=["旧页"],after={"旧页":"pass"})
        self.assertTrue(restart(self.data)["ready"])

    def test_no_patch(self):
        data=json.loads(json.dumps(self.data).replace("b"*64,"a"*64))
        data["holdouts"][0]["data"]["frozen"]["repair"]=False
        with self.assertRaises(ValueError):
            restart(data)

    def test_outside(self):
        r = reconcile(["A"],{"B":"pass"},{"B":"fail","C":"skip"})
        self.assertEqual((r["failed"],r["regressed"],r["executed"]),(["B"],["B"],0))
        self.assertEqual(set(r["pending"]),{"A","C"})

    def test_repeated_receipt(self):
        a,b=self.data["candidate"]["reviews"]
        b["evidence"]=a["evidence"]
        with self.assertRaises(ValueError):
            restart(self.data)

    def test_conflicting_contract(self):
        self.data["coverage"]["rules"]["F-1"]["basis"]="允许重复写入"
        with self.assertRaises(ValueError):
            restart(self.data)


class Session47(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        (self.root/"spec.md").write_text("重启保留数据",encoding="utf8")
        paths=["spec.md"]
        self.token=snapshot(self.root,paths)["token"]
        self.req=dict(phase="initial",scope="重启",basis="保存要求",paths=paths,token=self.token,
                      revision=0,checks=[dict(id="C",required=True,expected="重启后保留",
                      evidence="重启后读回 3 行",result="pass",method="runtime",
                      observed="runtime",environment="测试机 01")])

    def invoke(self,action="preview",code=0):
        r=subprocess.run([sys.executable,"-B","-X","utf8",ENTRY,action,"cycle47","-"],
                         input=json.dumps(self.req),cwd=self.root,timeout=15,capture_output=True,encoding="utf8")
        self.assertEqual(r.returncode,code,r.stderr or r.stdout[:120])
        return json.loads(r.stdout) if not code else r.stderr

    def test_pending_words(self):
        self.req["phase"]="acceptance"
        self.assertEqual(self.invoke()["verdict"],"通过")
        for word in ("未测","待验证","pending","未执行"," SKIP "):
            with self.subTest(word=word):
                self.req["checks"][0]["evidence"]=word
                self.invoke(code=2)

    def test_history_persists_between_processes(self):
        self.req["regression"]=dict(version=self.token,expected=["A"],after={"A":"pass","B":"fail"})
        self.assertEqual(self.invoke("record")["verdict"],"不通过")
        self.req.update(revision=1,phase="regression")
        del self.req["regression"]
        self.assertEqual(self.invoke()["verdict"],"待验证")
        self.req["regression"]=dict(version=self.token,expected=["A"],after={"A":"pass"})
        row=self.invoke("record")
        self.assertEqual(row["verdict"],"待验证")
        self.assertIn("B",row["regression"]["pending"])
        self.req.update(revision=2,phase="acceptance")
        self.req["regression"]["after"]["B"]="pass"
        self.assertEqual(self.invoke("record")["verdict"],"通过")

    def test_wrong_snapshot(self):
        self.req["regression"]=dict(version="a"*64,expected=["A"],after={"A":"pass"})
        self.invoke(code=2)

    def test_two_delayed_failures_across_processes(self):
        template=json.loads((ENTRY.parents[1]/"templates/round.json").read_bytes())
        self.req.update(checks=template["checks"],findings=template["findings"],
                        test_links={"F-001":["T-87"]},
                        regression=dict(version=self.token,expected=["T-87"],after={"T-87":"fail"}))
        row=self.invoke("record")
        self.req.update(phase="regression",findings=[],continuation="按原条件重测")
        for batch in (1,2):
            (self.root/"spec.md").write_text("候选"+str(batch),encoding="utf8")
            token=snapshot(self.root,self.req["paths"])["token"]
            self.req.update(token=token,revision=row["revision"],
                            events=[dict(id="F-001",action="fixed",evidence=f"修复入口 {batch}")])
            self.req["regression"].update(version=token,after={"T-87":"skip"})
            self.req["checks"][0].update(result="pending",evidence="待验证")
            row=self.invoke("record")
            self.req.update(revision=row["revision"],events=[])
            self.invoke(code=2)
            self.req["events"]=[dict(id="F-001",action="failed",evidence=f"复测 {batch} 仍无入口")]
            self.req["regression"]["after"]["T-87"]="fail"
            self.req["checks"][0].update(result="fail",evidence=f"入口缺失 {batch}")
            row=self.invoke("record")
            self.assertEqual(row["issues"][0]["failures"],batch)
            self.assertEqual(bool(row["stop"]),batch==2)
        self.req.update(revision=row["revision"],phase="acceptance",events=[])
        self.assertIn("停止",self.invoke(code=2))

    def test_linked_defect_reopens_only_after_confirmation(self):
        template=json.loads((ENTRY.parents[1]/"templates/round.json").read_bytes())
        self.req.update(checks=template["checks"],findings=template["findings"],
                        test_links={"F-001":["T-87"]},
                        regression=dict(version=self.token,expected=["T-87"],after={"T-87":"fail"}))
        self.invoke("record")
        del self.req["test_links"]
        self.req.update(phase="regression",revision=1,findings=[],events=[
            dict(id="F-001",action="fixed",evidence="已补重试按钮"),
            dict(id="F-001",action="verified",evidence="独立导入后成功重试")])
        self.req["checks"][0].update(result="pass",evidence="当前页重试成功")
        self.assertIn("关联测试",self.invoke(code=2))
        self.req["regression"]["after"]["T-87"]="pass"
        self.assertEqual(self.invoke("record")["issues"][0]["state"],"closed")
        self.req.update(phase="acceptance",revision=2,events=[])
        self.req["regression"]["after"]["T-87"]="fail"
        row=self.invoke()
        self.assertEqual(row["regression"]["recheck"],{"F-001":["T-87"]})
        self.assertEqual(row["verdict"],"不通过")
        self.req["events"]=[dict(id="F-001",action="reopen",reason="核实旧入口再现",evidence="本次重启后仅剩关闭按钮")]
        self.assertEqual(self.invoke("record")["counts"]["复发"],1)
