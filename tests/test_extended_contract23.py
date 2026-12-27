"""开发库扩展测试。安装包保留独立运行的主链自检。"""
from argparse import Namespace
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / 'structured-review'
sys.path.insert(0, str(SKILL / "scripts"))
from model import normalize
from path_pack import pack_paths, unpack_paths
from model_pack import pack_model, unpack_model
from path_brief import brief_paths, restore_brief
from path_target import route
from paths import compact_paths, generate_paths
from review import run
from validate import validate_finding, check_links


def edge(name, src, dst, **fields):
    return {"id": name, "from": src, "to": dst, "action": name, **fields}


def model(edges, initial):
    return normalize(dict(version=2, start="入口", states=["入口", "处理中", "失败", "完成", "隔离"],
                          terminals=["完成"], requirements=["R1", "R2"], initial=initial, edges=edges))


class PathContracts(unittest.TestCase):
    def test_pairs_keep_failure_exit(self):
        m = model([edge("A","入口","处理中"),edge("B","入口","处理中"),
                   edge("C","处理中","完成"),edge("D","处理中","失败",failure=True)], {})
        result = generate_paths(m,pairs=True)
        self.assertEqual(result["pairs"]["covered"],4)
        self.assertEqual(generate_paths(m,pairs=True,max_paths=1)["paths"][0]["failures"],["D"])

    def test_target_before_write_and_short_packet(self):
        self.assertEqual(route(dict(reliable=True,recovery=True,bounded=True)), "local")
        m = model([edge("E1","入口","完成",guard={"授权":True},set={"授权":False})],{"授权":None})
        result = generate_paths(m,target="E1",observe=["授权"])
        self.assertEqual(result["witness"]["before"],[[True]])
        payload = brief_paths(m,result)
        self.assertEqual(restore_brief(m,payload),result)
        m["initial"]["授权"]=False
        with self.assertRaises(ValueError):
            restore_brief(m,payload)

    def test_changed_state_retry_can_repeat_same_edge(self):
        m = model([edge("提交", "入口", "处理中"),
                   edge("异常", "处理中", "失败", guard={"重试": False}, failure=True),
                   edge("返回", "失败", "入口", set={"重试": True}),
                   edge("入库", "处理中", "完成", guard={"重试": True})], {"重试": False})
        plan = generate_paths(m)
        packed = dict(pack_paths(m, plan), dictionary=pack_model(m))
        self.assertEqual(unpack_paths(unpack_model(packed["dictionary"]), packed), plan)
        p, = plan["paths"]
        self.assertEqual(p["edges"], ["提交", "异常", "返回", "提交", "入库"])
        self.assertEqual(p["failures"], ["异常"])
        self.assertTrue(p["terminal"])
        self.assertFalse(p["assumptions"])

    def test_unknown_consistent_until_written(self):
        m = model([edge("读取", "入口", "处理中", guard={"权限": False}),
                   edge("越权", "处理中", "完成", guard={"权限": True}),
                   edge("授权", "处理中", "失败", set={"权限": True}),
                   edge("复核", "失败", "完成", guard={"权限": True})], {"权限": None})
        out = generate_paths(m)
        self.assertEqual(out["paths"][0]["assumptions"], {"权限": False})
        self.assertEqual(out["paths"][0]["edges"], ["读取", "授权", "复核"])
        self.assertEqual(compact_paths(out)["uncovered"], {"越权": "guard"})
        self.assertEqual(compact_paths(out)["paths"][0]["assumptions"], {"权限": False})

    def test_impossible_guards_and_disconnected_states(self):
        m = model([edge("拒绝", "入口", "失败", guard={"权限": True}),
                   edge("孤立", "隔离", "完成"), edge("重试", "失败", "入口")], {"权限": False})
        out = compact_paths(generate_paths(m))
        self.assertFalse(out["paths"])
        self.assertEqual(out["uncovered"], {"拒绝": "guard", "孤立": "unreachable", "重试": "unreachable"})

    def test_invalid_budgets(self):
        m = model([edge("结束", "入口", "完成")], {})
        for key, high in (("time_ms", 30001), ("max_paths", 513), ("max_steps", 129)):
            for value in (True, None, 0, -1, "2", 0.5, high):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    generate_paths(m, **{key: value})

    def test_focus_keeps_prefix_and_exit(self):
        m = model([edge("无关", "入口", "完成"), edge("进入", "入口", "处理中"),
                   edge("异常", "处理中", "失败", failure=True), edge("退出", "失败", "完成")], {})
        out = generate_paths(m, focus={"异常"}, max_paths=1)
        self.assertEqual(out["covered"], ["异常"])
        self.assertEqual(out["paths"][0]["edges"], ["进入", "异常", "退出"])
        self.assertFalse(out["summary"]["executed"])


class LedgerContracts(unittest.TestCase):
    def setUp(self):
        self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))

    def test_basis_checked_when_present(self):
        req = self.req
        item = req["findings"][0]
        original = validate_finding(item)
        item["severity_basis"] = dict(impact="local", grade="E2", evidence="模拟证据", required_failed=True)
        with self.assertRaisesRegex(ValueError, "定级依据不一致"):
            validate_finding(item)
        item["level"] = "P2"
        self.assertEqual(validate_finding(item), original)
        check_links(item, {"AC1": req["checks"][0]}, "initial")
        with self.assertRaisesRegex(ValueError, "必要项"):
            check_links(item, {"AC1": dict(req["checks"][0], result="pass")}, "initial")

    def test_preview_record_and_recurrence(self):
        req = self.req
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for name in ("spec.md", "prototype.html"):
                (root / name).write_text("测试输入", "utf8")

            def call(action, *args):
                with patch("sys.stdin", StringIO(json.dumps(req))):
                    return run(root, Namespace(action=action, case="check", inputs=list(args)))

            req["token"] = call("scan", *req["paths"])["token"]
            req["events"] = [dict(id="F-001", action="fixed", evidence="补丁"),
                             dict(id="F-001", action="verified", evidence="独立回放成功")]
            preview = call("preview", "-")
            self.assertFalse((root / "reviews").exists())
            first = call("record", "-")
            receipt = call("receipt")
            self.assertTrue(receipt["recorded"])
            self.assertEqual(receipt["verdict"], first["verdict"])
            self.assertNotIn("request", receipt)
            with self.assertRaises(ValueError):
                run(root, Namespace(action="receipt", case="check", inputs=[], since=2))
            self.assertEqual(first["issues"], preview["issues"])
            req.update(phase="regression", revision=1, findings=[],
                       events=[dict(id="F-001", action="reopen", reason="新材料", evidence="独立回放成功")])
            with self.assertRaisesRegex(ValueError, "新证据"):
                call("record", "-")
            self.assertEqual(call("show"), first)
            req["events"][0]["evidence"] = "另一输入重现"
            call("record", "-")
            view = call("patterns")
            self.assertEqual(view["recurrences"], 1)
            ref = view["suggestions"][0]["events"][0]
            self.assertEqual((ref["id"], ref["round"], ref["event"]), ("F-001", 2, 4))
            self.assertEqual(ref["verified"]["event"], 3)
