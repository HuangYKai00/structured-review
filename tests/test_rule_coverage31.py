"""V3.1 入口盘点与测试揭晓边界。"""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "structured-review/scripts"))
from rule_coverage import coverage
from holdout import holdout


class Coverage(unittest.TestCase):
    def setUp(self):
        scans = dict(requirements=dict(evidence="需求 1", entries=["点击"]),
                     dispatch=dict(evidence="键盘处理器", entries=["键盘"]),
                     effects=dict(evidence="写回点", entries=["点击", "键盘"]))
        entries = {key: dict(location=key+" 处理器", normal=["可读"], counter=["过期"], excluded="")
                   for key in ("点击", "键盘")}
        self.req = dict(version="快照 A", anchors={"F-1":dict(version="快照 A",entries=["点击","键盘"],previous=[],evidence="按钮与快捷键绑定位置 1、2")},
                        rules={"F-1": dict(basis="需求 1", sources=scans, entries=entries)},
                        results={})

    def test_missing_entry_refused(self):
        self.req["rules"]["F-1"]["entries"].pop("键盘")
        with self.assertRaises(ValueError):
            coverage(self.req)

    def test_shared_omission_and_missing_anchor(self):
        item=self.req['rules']['F-1']
        item['entries'].pop('键盘')
        for source in item['sources'].values():
            source['entries']=['点击']
        self.req['results']={'F-1/点击/'+k:dict(version='快照 A',status='pass',evidence='本版记录') for k in ['可读','过期']}
        out=coverage(self.req)
        self.assertFalse(out['ready'])
        self.assertIn('F-1/键盘',out['unmapped'])
        a=self.req['anchors']['F-1']
        a.update(entries=['点击'],previous=['键盘'])
        self.assertFalse(coverage(self.req)['ready'])
        self.req.pop('anchors')
        self.assertFalse(coverage(self.req)['ready'])

    def test_two_checks_per_entry(self):
        keys = coverage(self.req)["pending"]
        self.assertEqual(len(keys), 4)
        self.req["results"] = {key: dict(version="快照 A", status="pass", evidence="本版页面") for key in keys}
        self.assertTrue(coverage(self.req)["ready"])
        self.req["results"][keys[0]]["status"] = "fail"
        self.assertEqual(coverage(self.req)["failed"], [keys[0]])

    def test_drift_and_relabel(self):
        self.req["results"] = {"F-1/点击/可读": dict(version="快照 B", status="pass", evidence="另一版")}
        with self.assertRaises(ValueError):
            coverage(self.req)
        self.req["results"]["F-1/点击/不存在"] = self.req["results"].pop("F-1/点击/可读")
        with self.assertRaises(ValueError):
            coverage(self.req)

    def test_excluded_requires_no_tests(self):
        row = self.req["rules"]["F-1"]["entries"]["键盘"]
        row["excluded"] = "静态文本，仅展示"
        with self.assertRaises(ValueError):
            coverage(self.req)
        row.update(normal=[], counter=[])
        self.assertEqual(coverage(self.req)["excluded"], ["F-1/键盘"])


class Holdout(unittest.TestCase):
    def setUp(self):
        self.suite = dict(author="作者", project="例程", baseline="a"*64, nonce="b"*64,
                          files={"独立用例.cjs": "c"*64}, cases=["例 1", "例 2"])
        sealed = holdout(dict(action="seal", data=self.suite))
        self.record = dict(
            sealed=dict(commit=sealed, time="2026-01-01T10:00:00+08:00", witness="主审"),
            frozen=dict(version="d"*64, time="2026-01-01T10:10:00+08:00", repair=True, repairer="主审"),
            reveal=dict(suite=self.suite, version="d"*64, time="2026-01-01T10:11:00+08:00",
                        runner="作者", results={"例 1": dict(status="pass", evidence="日志第1行")}))
        self.req = dict(action="reveal", data=self.record)

    def test_pending_then_ready(self):
        self.assertEqual(holdout(self.req)["pending"], ["例 2"])
        self.record["reveal"]["results"]["例 2"] = dict(status="pass", evidence="日志第2行")
        self.assertTrue(holdout(self.req)["ready"])

    def test_reopen_or_tamper_rejected(self):
        for key, value in (("time","2026-01-01T10:01:00+08:00"), ("version","a"*64), ("runner","主审")):
            req = deepcopy(self.req)
            req["data"]["reveal"][key] = value
            with self.assertRaises(ValueError):
                holdout(req)
        self.suite["files"]["独立用例.cjs"] = "e"*64
        with self.assertRaises(ValueError):
            holdout(self.req)

    def test_seal_does_not_disclose_tests(self):
        sealed = self.record["sealed"]["commit"]
        self.assertNotIn("files", sealed)
        self.assertNotIn("cases", sealed)
        self.assertEqual(sealed["count"], 2)


if __name__ == "__main__":
    unittest.main()
