"""不依赖分词器的新版评测防回退测试。"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import benchmark_v213 as bench
import eval_v213 as analysis
import fixed_v213 as fixed
import packet_v213 as question
import study_v213 as design
from packet_v212 import read, DATA as OLD
from snapshot import digest

DATA = fixed.DATA
FINAL = fixed.FINAL


class Study213(unittest.TestCase):
    def test_original_cli_outputs(self):
        baseline = read("original", DATA)
        checked = set()
        for n in "123":
            rows = question.extractions("d"+n)
            for case in design.order(n):
                if question.request(case,"d") is None:
                    continue
                m = question.model_for(case,rows)
                code = digest(m)
                result = bench.pack_paths(m,question.generate_paths(m))
                text = json.dumps(result,ensure_ascii=False,separators=(",",":"))+"\n"
                self.assertEqual(analysis.hashed(text),baseline[code]["sha256"])
                checked.add(code)
        self.assertEqual(checked, set(baseline))
        self.assertEqual(len(checked),18)

    def test_coverage_at_equal_limits(self):
        expected = read("paths", DATA)
        self.assertEqual(bench.compare(OLD/"stress","1"),expected["stress"])
        for name, counts in (("stress",[4,6,6,8]),("holdout",[30]*4)):
            group = expected[name]
            actual = [sum(bool(r[mode]["visible"]) for r in group.values())
                      for mode in ["default12","target12","default24","target24"]]
            self.assertEqual(actual,counts)
        for k in ["72","73","74","79"]:
            item = expected["stress"][k]
            self.assertTrue(item["target24"]["shortest"])
            if k in ("74","79"):
                self.assertIn("max_steps",item["target12"]["stopped"])

    def test_no_gold_or_old_reviews_in_prompt(self):
        def public(name,*args):
            self.assertIn(name,("cases","resources"))
            return read(name,*args)
        with patch.object(design,"read",side_effect=public), patch.object(question,"read",side_effect=public):
            for n in "123":
                for a, size in zip("bdt",(0,18,16)):
                    packet = question.packet(a+n)
                    self.assertEqual(packet.count(" 候选链 "),size)
                    self.assertNotIn("shortest",packet)
                    self.assertNotIn("是否命中",packet)
                for c in design.order(n):
                    if question.request(c,"t"):
                        self.assertEqual(set(question.request(c,"t")),{"target","observe","max_steps"})

    def test_new_pairs_and_receipts(self):
        for folder in (DATA,FINAL):
            actual,rows = analysis.scores(len,folder)
            stored = read("result",folder)
            self.assertEqual(actual["receipts"],stored["receipts"])
            self.assertEqual(actual["graphs"],stored["graphs"])
            for a,arm in actual["arms"].items():
                self.assertEqual(arm["cases"],stored["arms"][a]["cases"])
                self.assertEqual(len(arm["cases"]),20)
                self.assertEqual(len(rows[a]),60)
            for g in actual["graphs"].values():
                self.assertTrue(all(r["exact"] and r["same_values"] for r in g.values()))
            self.assertEqual(actual["arms"]["t"]["summary"]["success"],60)
            self.assertEqual(stored["paired"]["t-d"]["success"]["losses"],[])

    def test_fixed_quality_replay(self):
        for folder in (DATA,FINAL):
            for arm in "fg":
                saved = read("fixed/scores",folder)[arm]
                for sample in saved["runs"]:
                    sample.update(input_tokens=0,output_tokens=0)
                    self.assertFalse(sample["grade_errors"] or sample["deviations"])
                    self.assertTrue(all(sample.get("chains",{}).values()))
                self.assertEqual(saved,fixed.evaluate(arm,lambda _:[],folder))
