"""只在临时目录执行写入测试。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
from snapshot import snapshot, diff, digest
from ledger import advance
from review import render


def event(action, id="F-001", **more):
    return dict(action=action, id=id, evidence="记录 " + action, **more)


class TestReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.spec = self.root / "spec.md"
        self.spec.write_text("规范", encoding="utf8")
        (self.root / "prototype.html").write_text("原型", encoding="utf8")
        self.data = json.loads((SKILL / "templates/round.json").read_text(encoding="utf8"))
        self.snap = snapshot(self.root, self.data["paths"])
        self.data["token"] = self.snap["token"]
        self.item = self.data["findings"][0]
        self.good = dict(self.data["checks"][0], result="pass", evidence="回放通过")
        self.prev = advance({}, self.data, self.snap)

    def step(self, prev=None, phase="regression", events=(), findings=(), **kwargs):
        prev = self.prev if prev is None else prev
        data = dict(self.data, revision=prev.get("revision", 0), phase=phase, events=list(events),
                    findings=list(findings), checks=[self.good])
        data.update(kwargs)
        return advance(prev, data, self.snap)

    def first(self, *findings, **kw):
        return self.step({}, "initial", findings=findings, **kw)

    def cli(self, *args, data=None, expected=0, error=None):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPTS/"review.py"), *args],
                                cwd=self.root, encoding="utf8", capture_output=True,
                                input=json.dumps(data, ensure_ascii=False) if data else "")
        self.assertEqual(result.returncode, expected, result.stderr)
        if error is not None:
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, "")
        return result.stdout

    def test_clean(self):
        self.assertEqual(self.first()["verdict"], "通过")

    def test_blocking_even_if_check_passes(self):
        self.assertEqual(self.first(self.item)["verdict"], "不通过")

    def test_required_fail(self):
        self.assertEqual(self.first(checks=self.data["checks"])["verdict"], "不通过")

    def test_front_pending(self):
        c = dict(self.good, result="pending", evidence="未获前台许可")
        self.assertEqual(self.first(checks=[c])["verdict"], "待验证")

    def test_optional_pending(self):
        c = dict(self.good, id="另一项", required=False, result="pending")
        self.assertEqual(self.first(checks=[self.good, c])["verdict"], "有条件通过")

    def test_wrong_environment(self):
        c = dict(self.good, method="foreground", observed="runtime")
        with self.assertRaises(ValueError):
            self.first(checks=[c])
        c["observed"] = "foreground"
        self.assertEqual(self.first(checks=[c])["verdict"], "通过")

    def test_no_downgraded_method(self):
        p = self.first(checks=[dict(self.good, method="foreground", result="pending")])
        with self.assertRaises(ValueError):
            self.step(p)

    def test_reused_pass_after_changes(self):
        p = self.first()
        self.spec.write_text("新内容", encoding="utf8")
        self.snap = snapshot(self.root, self.data["paths"])
        with self.assertRaises(ValueError):
            self.step(p, token=self.snap["token"])
        c = dict(self.good, rechecked="已回放当前版本")
        self.assertEqual(self.step(p, token=self.snap["token"], checks=[c])["verdict"],"通过")

    def test_required_excluded(self):
        with self.assertRaises(ValueError):
            self.first(checks=[dict(self.good, result="excluded")])

    def test_duplicate_title_change(self):
        r = self.step(findings=[dict(self.item, title="不能重新操作", node=" Parse-Error ")])
        self.assertEqual((len(r["issues"]), r["counts"]), (1, {"重复": 1}))

    def test_same_title_different_cause(self):
        r = self.first(self.item, dict(self.item, cause="retry-disabled"))
        self.assertEqual(r["issues"][1]["id"], "F-002")

    def test_suggestions(self):
        # 无关建议与风险不继承 P1 模板的阻塞标记和必要条件。关联风险另测。
        r = self.first(*(dict(self.item, cause=k, level=k, grade="E1", blocking=False, check_ids=[])
                         for k in "SNR"))
        self.assertEqual(r["verdict"], "通过")
        self.assertNotIn("新增缺陷", r["counts"])

    def test_no_evidence(self):
        with self.assertRaises(ValueError):
            self.first(dict(self.item, grade="E1"))

    def test_no_decision(self):
        with self.assertRaises(ValueError):
            self.step(events=[event("reject")])

    def test_defer(self):
        prev = self.first(dict(self.item, level="P3", blocking=False))
        self.assertEqual(prev["verdict"], "待验证")
        r = self.step(prev, events=[event("defer", decision="用户同意延期")])
        self.assertEqual(r["verdict"], "有条件通过")

    def test_no_block_defer(self):
        with self.assertRaises(ValueError):
            self.step(events=[event("defer", decision="暂缓")])

    def test_verify_only_after_fixed(self):
        with self.assertRaises(ValueError):
            self.step(events=[event("verified")])
        self.assertEqual(self.step(events=[event("fixed")])["verdict"], "不通过")
        r = self.step(events=[event("fixed"), event("verified")])
        self.assertEqual(r["verdict"], "通过")

    def test_regression(self):
        f = dict(self.item, trigger="repeat-click", source="回归")
        r = self.step(events=[event("fixed"), event("verified")], findings=[f])
        self.assertEqual(r["counts"]["来源-回归"], 1)
        self.assertEqual(r["verdict"], "不通过")

    def test_user_rejected(self):
        r = self.step(phase="supplement", events=[event("reject", decision="经用户确认无此需求")])
        self.assertEqual(self.step(r)["verdict"], "通过")
        with self.assertRaises(ValueError):
            self.step(r, findings=[self.item])
        with self.assertRaises(ValueError):
            self.step(r, events=[dict(event("reopen", reason="重复"), evidence=self.item["evidence"])])

    def test_reopen(self):
        prev = self.step(events=[event("fixed"), event("verified")])
        r = self.step(prev, "acceptance", events=[event("reopen", reason="新版本重现")])
        self.assertEqual(r["counts"]["复发"], 1)
        self.assertEqual(r["verdict"], "不通过")

    def test_cycle(self):
        p = self.first(self.item, dict(self.item, cause="other"))
        events = [event(a, i) for i in ("F-001", "F-002") for a in ("fixed", "verified")]
        events += [event("reopen", i, reason="修复造成回归", caused_by=j)
                   for i,j in [("F-001","F-002"),("F-002","F-001")]]
        self.assertIn("修复相互破坏", self.step(p, events=events)["stop"])

    def test_double_failure(self):
        p = self.step(events=[event("fixed"),event("failed")]*2)
        self.assertTrue(p["stop"])
        with self.assertRaises(ValueError):
            self.step(p, "acceptance")

    def test_first_only(self):
        p = self.first(first_only=True)
        with self.assertRaises(ValueError):
            self.step(p)

    def test_hard_stop_during_batch(self):
        with self.assertRaises(ValueError):
            self.step(events=[event("fixed"),event("failed")]*2+[event("fixed")])

    def test_verification_has_own_evidence(self):
        with self.assertRaises(ValueError):
            self.step(events=[event("fixed"), dict(event("verified"), evidence="记录 fixed")])

    def test_summary_unique(self):
        r = self.step(findings=[self.item, self.item])
        self.assertEqual(r["stats"]["问题总数"], 1)
        self.assertEqual(r["stats"]["分级"], {"P1":1})
        self.assertEqual(r["counts"]["重复"], 2)

    def test_budget(self):
        p = self.step(phase="supplement")
        with self.assertRaises(ValueError):
            self.step(p, "supplement")
        r = self.step(self.step(p), "acceptance")
        self.assertTrue(r["stop"])
        with self.assertRaises(ValueError):
            self.step(r, "initial")
        self.assertEqual(self.step(r,"initial", restart_authorization="用户要求重审")["issues"][0]["id"],"F-001")

    def test_scope(self):
        for arg in [dict(scope="扩大"), dict(basis="新规范"),dict(revision=0),
                    dict(checks=[dict(self.good, required=False)]), dict(checks=[])]:
            with self.assertRaises(ValueError):
                self.step(**arg)

    def test_reclassify(self):
        r = self.first(dict(self.item, level="R", grade="E1"))
        p = self.step(r, events=[event("reclassify", reason="有直接证据", finding=self.item)])
        self.assertEqual(p["verdict"], "不通过")

    def test_change_detected(self):
        self.spec.write_text("变化", encoding="utf8")
        now = snapshot(self.root, self.data["paths"])
        self.assertEqual(diff(self.snap, now), ["spec.md"])
        with self.assertRaises(ValueError):
            advance({}, self.data, now)

    def test_untracked_add_delete(self):
        p = self.root / "src"
        p.mkdir()
        old = snapshot(self.root, ["src"])
        f = p/"new.txt"
        f.write_bytes(b"1")
        mid = snapshot(self.root, ["src"])
        self.assertEqual(diff(old, mid), ["src/new.txt"])
        f.unlink()
        self.assertEqual(diff(mid, snapshot(self.root, ["src"])), ["src/new.txt"])

    def test_missing(self):
        self.spec.unlink()
        self.snap = snapshot(self.root, self.data["paths"])
        self.assertEqual(self.first(token=self.snap["token"])["verdict"], "待验证")

    def test_read_only(self):
        orig = snapshot(self.root, ["."])
        self.cli("scan", "验证", "spec.md")
        self.cli("preview","验证","-",data=self.data)
        self.assertFalse((self.root/"reviews").exists())
        self.assertEqual(orig, snapshot(self.root, ["."]))

    def test_safe_paths(self):
        for p in ["..", str(self.spec), "reviews/a", ".git/HEAD"]:
            with self.assertRaises(ValueError):
                snapshot(self.root,[p])
        self.cli("scan","../outside","spec.md",expected=2)

    def test_existing_dir(self):
        folder = self.root / "reviews" / "导入"
        folder.mkdir(parents=True)
        self.cli("record","导入","-",data=self.data,expected=2)
        self.assertFalse(list(folder.iterdir()))

    def test_cli_across_processes(self):
        self.cli("record","导入","-",data=self.data)
        self.cli("record","导入","-",data=self.data,expected=2)
        self.spec.write_text("版本2", encoding="utf8")
        scan = json.loads(self.cli("scan","导入"))
        self.assertEqual(scan["changes"], ["spec.md"])
        r = dict(self.data, token=scan["token"],phase="regression", revision=1,
                 checks=[self.good], events=[event("fixed"),event("verified")],findings=[])
        self.cli("record","导入","-",data=r)
        self.assertIn("F-001",self.cli("report","导入"))
        state = json.loads(self.cli("show","导入"))
        self.assertEqual(state["verdict"], "通过")
        self.assertEqual(state["issues"][0]["state"], "closed")
        self.cli("record","另一个","-",data=dict(self.data, token=scan["token"]))
        (self.root/"reviews"/"导入"/"R000001.json").write_text("{}", encoding="utf8")
        self.cli("show","导入",expected=2)
        self.assertIn("不通过", self.cli("report","另一个"))

    def test_bundle(self):
        main = (SKILL/"SKILL.md").read_text(encoding="utf8")
        for folder in ("checklists", "references"):
            for path in (SKILL / folder).glob("*.md"):
                self.assertIn(f"({folder}/{path.name})", main)
        self.assertIn("F-001",render(self.prev))

    def test_changed_expectation_needs_recheck(self):
        p = self.first()
        c = dict(self.good, expected="自动恢复并续传")
        with self.assertRaisesRegex(ValueError, "rechecked"):
            self.step(p, "acceptance", checks=[c], basis_change="用户提高标准")
        checked = dict(c, evidence="新版本自动续传成功", observed="static")
        r = self.step(p, "acceptance", checks=[checked], basis_change="用户提高标准")
        self.assertEqual(r["verdict"], "通过")

    def test_restarted_cycle_and_renamed_check(self):
        p = self.first(first_only=True)
        self.spec.write_text("新版本", encoding="utf8")
        self.snap = snapshot(self.root, self.data["paths"])
        c = dict(self.good, id="AC-new", evidence="  回放通过  ")
        args = dict(restart_authorization="用户明确重审", token=self.snap["token"])
        with self.assertRaisesRegex(ValueError, "rechecked"):
            self.step(p, "initial", checks=[c], **args)
        c["rechecked"] = "变更仅为页脚，原回放仍涵盖同一触发路径"
        self.assertEqual(self.step(p, "initial", checks=[c], **args)["verdict"], "通过")

    def test_restart_cannot_silently_drop_an_unresolved_required_risk(self):
        risk = dict(self.item, level="R", grade="E1", blocking=False)
        p = self.first(risk, first_only=True)
        self.assertEqual(p["verdict"], "待验证")
        new = dict(self.good, id="AC2", evidence="另一条独立回放")
        opts = dict(restart_authorization="用户要求重审")
        for checks in ([new], [new, dict(self.good, required=False, evidence="新的可选项证据")]):
            with self.assertRaisesRegex(ValueError, "F-001 重审丢失必要项"):
                self.step(p, "initial", checks=checks, **opts)
        mapped = dict(risk, check_ids=["AC2"], evidence="旧风险在 AC2 下仍缺运行证据")
        result = self.step(p, "initial", checks=[new], findings=[mapped], **opts)
        self.assertEqual(result["verdict"], "待验证")
        self.assertEqual(result["issues"][0]["check_ids"], ["AC1", "AC2"])
        self.assertEqual(p["issues"][0]["check_ids"], ["AC1"])
        decision = event("reject", decision="查明原判断错误，日志另有明确记录")
        self.assertEqual(self.step(p, "initial", checks=[new], events=[decision], **opts)["verdict"], "通过")

    def test_restart_allows_new_unrelated_optional_risk(self):
        p = self.first(first_only=True)
        risk = dict(self.item, level="R", grade="E1", blocking=False)
        checks = [dict(self.good, required=False, evidence="新可选项"),
                  dict(self.good, id="AC2", evidence="新必要项")]
        result = self.step(p, "initial", checks=checks, findings=[risk], restart_authorization="用户已批准变更")
        self.assertEqual(result["verdict"], "通过")

    def test_risk_reclassification_preserves_required_links(self):
        risk = dict(self.item, level="R", grade="E1", blocking=False)
        first = self.first(risk)
        renamed = dict(self.good, id="AC2", evidence="独立复验通过")
        for phase, check in (("initial", renamed), ("regression", self.good)):
            with self.subTest(phase=phase):
                def recheck(**changes):
                    finding = dict(risk, evidence="补充线索", **changes)
                    change = event("reclassify", finding=finding, reason="重新判断")
                    return self.step(first, phase, checks=[check], events=[change],
                                     restart_authorization="模拟用户重审")
                with self.assertRaisesRegex(ValueError, "丢失必要项"):
                    recheck(check_ids=[])
                self.assertEqual(recheck(check_ids=[check["id"]])["verdict"], "待验证")
                self.assertEqual(recheck(check_ids=[], blocking=True)["verdict"], "待验证")
                self.assertEqual(first["issues"][0]["check_ids"], ["AC1"])

    def test_same_round_reclassification_cannot_drop_link(self):
        risk = dict(self.item, level="R", grade="E1", blocking=False)
        free = dict(risk, check_ids=[])
        def change(finding):
            return event("reclassify", finding=finding, reason="依据更新")
        for finding, events in ((risk, [change(free)]), (free, [change(risk), change(free)])):
            with self.assertRaisesRegex(ValueError, "重分类丢失必要项"):
                self.first(finding, events=events)
        held = self.first(risk, events=[change(dict(free, blocking=True))])
        self.assertEqual(held["verdict"], "待验证")
        self.assertEqual(self.first(free, events=[change(free)])["verdict"], "通过")

    def test_reclassification_link_loss_refused_in_both_cli_paths(self):
        sample = SKILL.parent / "tests/fixtures/v2.0.3/reviews/linked"
        project = sample.parents[1]
        self.spec.write_bytes((project / "spec.md").read_bytes())
        (self.root / "prototype.html").write_bytes((project / "prototype.html").read_bytes())
        target = self.root / "reviews/linked"
        target.mkdir(parents=True)
        (target / ".structured-review-v1").touch()
        first = (sample / "R000001.json").read_bytes()
        (target / "R000001.json").write_bytes(first)
        req = json.loads((sample / "R000002.json").read_bytes())["request"]
        change = dict(req["findings"].pop(), check_ids=[])
        req["events"] = [event("reclassify", finding=change, reason="改号")]
        for action in ("preview", "record"):
            self.cli(action, "linked", "-", data=req, expected=2, error="丢失必要项")
            self.assertEqual((target / "R000001.json").read_bytes(), first)
            self.assertEqual(len(list(target.iterdir())), 2)
        change["check_ids"] = ["AC2"]
        self.assertEqual(json.loads(self.cli("preview", "linked", "-", data=req))["verdict"], "待验证")

    def test_delivery_report_retains_same_round_supplement_without_changing_legacy(self):
        p = self.first(self.item, dict(self.item, evidence="第二处失败分支也缺少重试入口"))
        self.assertEqual(len(p["issues"]), 1)
        self.assertNotIn("第二处失败分支", render(p))
        formal = render(p, blocking=True)
        self.assertEqual(formal.count("第二处失败分支"), 1)
        self.assertEqual(formal.count(self.item["evidence"]), 1)

    def test_changed_requirement_and_pending(self):
        for old in (dict(self.good, required=False), dict(self.good, result="pending")):
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, "rechecked"):
                self.step(self.first(checks=[old]))
        with self.assertRaisesRegex(ValueError, "rechecked"):
            self.step(self.first(), basis="新版本", basis_change="已修订")

    def test_observation_cannot_hide_fix(self):
        p = self.step(phase="supplement", events=[event("fixed")])
        obs = [dict(self.item, evidence="补充定位")]
        with self.assertRaisesRegex(ValueError, "独立验证"):
            self.step(p, findings=obs, events=[dict(event("verified"), evidence="记录   FIXED ")])
        r = self.step(p, findings=obs, events=[event("verified", attempt=1)])
        self.assertEqual(r["issues"][0]["history"][-1]["attempt"], 1)
        self.assertEqual(r["verdict"], "通过")

    def test_recurrence_requires_new_verification(self):
        history = [event("fixed"), event("verified"), event("reopen", reason="新版本复发"),
                   dict(event("fixed"), evidence="补丁B")]
        for last in (event("verified"), dict(event("verified", attempt=1), evidence="验证B")):
            with self.subTest(last=last), self.assertRaises(ValueError):
                self.step(events=history + [last])
        r = self.step(events=history + [dict(event("verified"), evidence="验证B")])
        self.assertEqual(r["issues"][0]["history"][-1]["attempt"], 2)
        self.assertEqual(r["verdict"], "通过")

    def test_reclassify_blocker_as_risk(self):
        risk = dict(self.item, level="R", grade="E1", check_ids=["AC1"], evidence="待回放")
        del risk["blocking"]
        def adjust(f):
            return self.step(events=[event("reclassify", finding=f, reason="仅有间接证据")])
        with self.assertRaises(ValueError):
            adjust(dict(risk, check_ids=[]))
        r = adjust(risk)
        i = r["issues"][0]
        self.assertEqual((i["id"], i["first"], i["level"]), ("F-001", 1, "R"))
        self.assertFalse(set(i) & {"actual", "location", "fix", "verify", "blocking", "impact", "expected"})
        self.assertEqual(i["history"][0]["observation"]["level"], "P1")
        self.assertEqual(r["verdict"], "待验证")
        self.assertIn("仅有间接证据", render(r))
        self.assertIn("关联条件　AC1", render(r))

    def test_risk_links_and_blocking(self):
        risk = dict(self.item, level="R", grade="E1", check_ids=[])
        self.assertEqual(self.first(risk)["verdict"], "待验证")
        self.assertEqual(self.first(dict(risk, blocking=False, check_ids=["AC1"]))["verdict"], "待验证")
        other = dict(self.good, id="AC2", required=False)
        optional = dict(risk, blocking=False, check_ids=["AC2"])
        p = self.first(optional, checks=[self.good, other])
        self.assertEqual(p["verdict"], "通过")
        r = self.step(p, findings=[dict(optional, check_ids=["AC1"])], checks=[self.good, other])
        self.assertEqual(r["verdict"], "待验证")
        for ids in (["不存在"], ["AC1", "AC1"], "AC1", [False]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.first(dict(risk, check_ids=ids))

    def test_strict_flags(self):
        for val in ("true", "false", 1, 0, None):
            with self.subTest(val=val):
                with self.assertRaises(ValueError):
                    self.first(first_only=val)
                with self.assertRaises(ValueError):
                    self.first(dict(self.item, level="R", blocking=val))
                with self.assertRaises(ValueError):
                    self.first(checks=[dict(self.good, required=val)])
        with self.assertRaises(ValueError):
            self.step(first_only=True)
        self.assertFalse(self.first(first_only=False)["stop"])

    def test_phase_permissions(self):
        for phase in ("supplement", "regression", "acceptance"):
            for level in ("S", "N"):
                f = dict(self.item, level=level, blocking=False, source="建议", check_ids=["AC1"])
                with self.subTest(phase=phase, level=level):
                    with self.assertRaises(ValueError):
                        self.step(self.first(), phase, findings=[f])
                    with self.assertRaises(ValueError):
                        self.step(self.prev, phase, events=[event("reclassify", finding=f, reason="改类")])
                    p = self.first(f, events=[event("reject", decision="已驳回")])
                    with self.assertRaises(ValueError):
                        self.step(p, phase, events=[event("reopen", reason="再次提出")])
        self.assertEqual(self.step(self.first(), "supplement", findings=[self.item])["verdict"], "不通过")

    def test_acceptance_findings_need_required_link(self):
        c = dict(self.good, required=False, id="optional")
        for ids in ([], ["optional"]):
            with self.assertRaises(ValueError):
                self.step(self.first(), "acceptance", findings=[dict(self.item, check_ids=ids)],
                          checks=[self.good, c])
        r = self.step(self.first(), "acceptance", findings=[dict(self.item, check_ids=["AC1"])])
        self.assertEqual(r["verdict"], "不通过")
        self.assertFalse(r["standalone_acceptance"])

    def test_standalone_acceptance(self):
        for phase in ("regression", "supplement"):
            with self.assertRaises(ValueError):
                self.step({}, phase)
        r = self.step({}, "acceptance")
        self.assertTrue(r["standalone_acceptance"])
        self.assertIn("独立验收", render(r))
        self.assertEqual(r["stop"], ["验收结束"])
        self.assertEqual(r["verdict"], "通过")
        with self.assertRaises(ValueError):
            self.step(r, "acceptance")
        c = dict(id="AC1", expected="窗口焦点恢复", required=True,
                 result="pending", method="foreground", evidence="缺前台授权")
        req = dict(self.data, phase="acceptance", checks=[c], findings=[])
        self.cli("preview", "单独验收", "-", data=req)
        self.assertFalse((self.root/"reviews").exists())
        self.cli("record", "单独验收", "-", data=req)
        report = self.cli("report", "单独验收")
        self.assertIn("独立验收 · 待验证", report)
        self.assertIn("真实前台 | 未记录", report)

    def test_report_methods_and_reasons(self):
        c = dict(self.good, method="foreground", observed="runtime", result="pending",
                 evidence="只跑了自动化", rechecked="旧结果已失效", environment="无头环境")
        r = self.first(checks=[c], impact_scope="仅导入流程")
        report = render(r)
        self.assertIn("真实前台 | 运行实测 | 无头环境 | pending", report)
        self.assertIn("旧结果已失效", report)
        self.assertIn("基准路径", report)
        self.assertIn("仅导入流程", report)
        with self.assertRaises(ValueError):
            self.first(checks=[dict(c, observed="unknown")])
        with self.assertRaises(ValueError):
            self.first(checks=[dict(self.good, observed="runtime")])
        closed = self.step(events=[event("fixed"), event("verified")])
        self.assertIn("变化路径", render(closed))
        self.assertIn("修复第 1 次", render(closed))
        r = self.step(closed, "acceptance", events=[event("reopen", reason="新版本重现")])
        self.assertIn("新版本重现", render(r))

    def test_environment_change_needs_current_recheck(self):
        p = self.first(checks=[dict(self.good, environment="A", rechecked="已复查 A")])
        c = dict(self.good, environment="B")
        with self.assertRaises(ValueError):
            self.step(p, checks=[c])
        with self.assertRaises(ValueError):
            self.step(p, checks=[dict(c, rechecked="已复查 A")])
        r = self.step(p, checks=[dict(c, rechecked="已复查 B")])
        self.assertEqual(r["verdict"], "通过")

    def test_no_expansion_but_existing_suggestion_can_be_observed(self):
        with self.assertRaises(ValueError):
            self.step(self.first(), findings=[dict(self.item, source="扩围")])
        suggestion = dict(self.item, level="S", blocking=False, source="建议")
        p = self.first(suggestion)
        r = self.step(p, findings=[suggestion])
        self.assertEqual(r["counts"], {"重复": 1})

    def test_v10_read_append_and_chain(self):
        fixture = Path(__file__).parent / "fixtures" / "v1.0"
        shutil.copytree(fixture, self.root, dirs_exist_ok=True)
        original = {p: p.read_bytes() for p in self.root.rglob("R*.json")}
        self.assertEqual(len(original), 3)
        old = json.loads(self.cli("show", "legacy"))
        self.assertEqual(old["revision"], 2)
        self.assertIn("用户不需要快捷键", self.cli("report", "legacy"))
        scan = json.loads(self.cli("scan", "legacy"))
        self.assertEqual(scan["changes"], [])
        checks = [self.good, dict(old["checks"][1], observed="foreground", result="pass",
                                  environment="合成桌面 v3", evidence="原生前台回放通过（测试样本）")]
        req = dict(self.data, phase="regression", revision=2, token=scan["token"],
                   findings=[], events=[event("verified")], checks=checks)
        repeated = dict(req, events=[dict(event("verified"), evidence="补丁已合并，等待验证")])
        self.cli("preview", "legacy", "-", data=repeated, expected=2)
        self.cli("preview", "legacy", "-", data=req)
        self.assertEqual(json.loads(self.cli("show", "legacy")), old)
        self.cli("record", "legacy", "-", data=req)
        self.cli("record", "legacy", "-", data=dict(req, revision=3, phase="acceptance", events=[]))
        result = json.loads(self.cli("show", "legacy"))
        self.assertEqual((result["revision"], result["verdict"]), (4, "通过"))
        self.assertEqual([(i["id"], i["state"]) for i in result["issues"]],
                         [("F-001", "closed"), ("F-002", "rejected")])
        for before, after in zip(old["issues"], result["issues"]):
            self.assertEqual(before["history"], after["history"][:len(before["history"])])
        self.assertIn("真实前台 | 真实前台", self.cli("report", "legacy"))
        stopped = json.loads(self.cli("show", "stopped"))
        self.assertEqual(stopped["stop"], ["用户限定首轮"])
        self.cli("record", "stopped", "-", data=dict(req, revision=1), expected=2)
        self.assertEqual(json.loads(self.cli("show", "stopped")), stopped)
        for p, raw in original.items():
            self.assertEqual(p.read_bytes(), raw)

    def test_v10_stopped_requires_authorized_restart(self):
        fixture = Path(__file__).parent / "fixtures" / "v1.0"
        shutil.copytree(fixture, self.root, dirs_exist_ok=True)
        path = self.root / "reviews" / "stopped" / "R000001.json"
        raw = path.read_bytes()
        previous = json.loads(raw)
        req = dict(previous["request"], revision=1, first_only=False)
        self.cli("record", "stopped", "-", data=req, expected=2)
        self.assertFalse((path.parent / "R000002.json").exists())
        req["restart_authorization"] = "用户明确要求重新全面审查（测试样本）"
        self.cli("record", "stopped", "-", data=req)
        r = json.loads(self.cli("show", "stopped"))
        self.assertEqual(r["previous"], digest(previous))
        self.assertEqual((r["revision"], r["stop"], r["verdict"]), (2, [], "不通过"))
        self.assertEqual(r["counts"], {"重复": 1})
        self.assertEqual([i["id"] for i in r["issues"]], ["F-001"])
        self.assertEqual(path.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
