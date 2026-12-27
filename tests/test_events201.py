"""V2.0.1 事件字段和重开证据。命令行测试仅写入临时项目。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
from ledger import advance
from lifecycle import check_event
from snapshot import snapshot


def event(action, evidence, **details):
    return dict(id="F-001", action=action, evidence=evidence, **details)


class EventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.req = json.loads((SKILL / "templates/round.json").read_text("utf8"))
        for name in self.req["paths"]:
            (self.root / name).write_text("测试文件", "utf8")
        self.snap = snapshot(self.root, self.req["paths"])
        self.req["token"] = self.snap["token"]
        self.item = self.req["findings"][0]

    def step(self, prev, *events):
        req = dict(self.req, phase="regression", revision=prev["revision"], findings=[], events=list(events))
        return advance(prev, req, self.snap)

    def test_reopen_normalizes_all_evidence_for_the_same_issue(self):
        self.item["evidence"] = "首条 Straße"
        more = dict(self.item, evidence="补充 Note")
        basis = dict(impact="core", alternative="none", required_failed=True, grade="E2", evidence="定级 Impact")
        changed = dict(self.item, evidence="重分类 Inner", severity_basis=basis)
        events = [
            event("reclassify", "改判 Outer", reason="补证", finding=changed),
            event("fixed", "修复 Patch"), event("failed", "失败 Failure"),
            event("fixed", "修复 Patch2"), event("verified", "通过 Success"),
            event("reopen", "重开 Again", reason="新版本复发"),
            event("fixed", "修复 Patch3"), event("verified", "通过 Latest"),
        ]
        prev = advance({}, dict(self.req, findings=[self.item, more], events=events), self.snap)
        original = deepcopy(prev)
        for old in (self.item, more, changed, basis, *events):
            text = "\t" + old["evidence"].upper().replace(" ", "\n \u3000") + " "
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, "新证据"):
                self.step(prev, event("reopen", text, reason="新理由"))
        self.assertEqual(prev, original)
        fresh = event("reopen", "首条 Straße，版本 3 重新出现", reason="原路径已失效")
        result = self.step(prev, fresh)
        self.assertEqual(result["counts"], {"复发": 1, "reopen": 1})
        self.assertEqual(result["issues"][0]["history"][-1], dict(fresh, round=2))

    def test_decision_reopen_needs_fresh_evidence_but_is_not_recurrence(self):
        # 可延期的样式问题与模板中失败的必要项无关。
        finding = dict(self.item, level="P3", blocking=False, check_ids=[])
        for action in ("defer", "accept", "reject"):
            decision = event(action, "裁决 Log", decision="用户裁决")
            prev = advance({}, dict(self.req, findings=[finding], events=[decision]), self.snap)
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, "新证据"):
                self.step(prev, event("reopen", " 裁决  LOG ", reason="再次提出"))
            fresh = event("reopen", "新材料", reason="裁决前提有变")
            self.assertEqual(self.step(prev, fresh)["counts"], {"reopen": 1})
            with self.assertRaisesRegex(ValueError, "caused_by"):
                self.step(prev, dict(fresh, caused_by="F-002"))

    def test_same_batch_and_cross_issue_references(self):
        self.req["findings"].append(dict(self.item, cause="另一原因", evidence="新的 Test"))
        prev = advance({}, self.req, self.snap)
        close = [event("fixed", "更新 Patch", attempt=1), event("verified", "本次验证", attempt=1)]
        fresh = event("reopen", "新的 test", reason="由另一修复触发", caused_by="F-002")
        with self.assertRaisesRegex(ValueError, "新证据"):
            self.step(prev, *close, dict(fresh, evidence="更新\tPATCH"))
        for other in (None, 0, [], " ", "F-001", "F-999"):
            with self.subTest(other=other), self.assertRaises(ValueError):
                self.step(prev, *close, dict(fresh, caused_by=other))
        result = self.step(prev, *close, fresh)
        self.assertEqual(result["links"], [["F-002", "F-001"]])
        self.assertEqual(result["counts"]["复发"], 1)

    def test_action_fields(self):
        valid = [
            *(event(a, "记录", attempt=1) for a in ("fixed", "verified", "failed")),
            *(event(a, "记录", decision="裁决") for a in ("reject", "accept", "defer")),
            event("reopen", "记录", reason="原因", caused_by="F-002"),
            event("reclassify", "记录", reason="原因", finding=self.item),
        ]
        keys = set().union(*(e.keys() for e in valid)) | {"round", "observation", "unknown", "state"}
        for e in valid:
            self.assertEqual(check_event(e), e["action"])
            for key in keys - e.keys():
                with self.subTest(action=e["action"], key=key), self.assertRaisesRegex(ValueError, key):
                    check_event({**e, key: None})
            for key in e:
                with self.subTest(action=e["action"], empty=key), self.assertRaises(ValueError):
                    check_event({**e, key: " "})
        for attempt in (True, False, 0, -1, "1", 1.0):
            with self.subTest(attempt=attempt), self.assertRaises(ValueError):
                check_event(event("fixed", "记录", attempt=attempt))
        for invalid in (None, [], {}, event("observation", "记录")):
            with self.assertRaises(ValueError):
                check_event(invalid)

    def test_preview_and_record_do_not_create_or_append_on_bad_event(self):
        def cli(command, req, expected):
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "review.py", command,
                                   "events", "-"], cwd=self.root, input=json.dumps(req),
                                  encoding="utf8", capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            if expected:
                self.assertFalse(proc.stdout)
                self.assertIn("observation", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

        def files():
            return {p.relative_to(self.root): p.read_bytes() if p.is_file() else None
                    for p in self.root.rglob("*")}

        bad = [event("fixed", "修复"), event("verified", "独立回放", observation=self.item)]
        for revision in (0, 1):
            req = dict(self.req, events=bad)
            if revision:
                cli("record", self.req, 0)
                req.update(phase="regression", revision=1, findings=[])
            before = files()
            for command in ("preview", "record"):
                cli(command, req, 2)
                self.assertEqual(files(), before)


if __name__ == "__main__":
    unittest.main()
