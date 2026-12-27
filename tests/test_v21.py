"""V2.1 旧题、提取、证据、分组、成本和历史契约。默认仅依赖标准库。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import eval_v21 as exp
import evidence_v21
import model_v21
import packet_v21 as prompts
import replay_v21 as legacy
import eval_v211 as candidate
from report import render
from review import read_history

load = legacy.load


class Compatibility21(unittest.TestCase):
    def test_ten_frozen_groups_eighteen_rounds(self):
        groups = sorted((ROOT / "tests/fixtures").glob("v*/reviews/*"))
        base = load("baseline")["ledger"]
        self.assertEqual({g.name for g in groups}, set(base))
        self.assertEqual(len(groups), 10)
        history = []
        for folder in groups:
            row = read_history(folder.parent.parent.resolve(), folder.resolve(), history, for_append=True)
            for key, body in (("show", json.dumps(row, ensure_ascii=False, indent=2)), ("report", render(row)),
                              ("report --blocking", render(row, blocking=True))):
                self.assertEqual(hashlib.sha256((body+"\n").encode()).hexdigest(), base[folder.name][key][1])
        self.assertEqual(len(history), 18)

    def test_fixed_questions_same_scores(self):
        # 历史题包保持原文，改版后的同名资料另行冻结并比对。
        prior = json.loads((ROOT / "tests/v213eval/final/resources.json").read_bytes())
        live = {k:prior[k] for k in legacy.old.previous.resources()}
        frozen = load("final/v2.1.0")
        self.assertEqual(set(live), set(frozen))
        self.assertEqual({k for k in live if live[k] != frozen[k]},
                         {"SKILL.md", "references/acceptance.md", "references/modeling.md"})
        docs = candidate.load("v2.1.1")
        current = json.loads((ROOT / "tests/v213eval/final/resources.json").read_bytes())
        self.assertEqual({k for k in docs if current[k] != docs[k]},
                         {"SKILL.md", "references/modeling.md", "references/extract.md"})
        latest = json.loads((ROOT / "tests/v22eval/resources.json").read_bytes())
        self.assertEqual(candidate.resources(), json.loads((ROOT / "tests/v24eval/current/resources.json").read_bytes()))
        self.assertEqual({k for k in current if current[k] != latest[k]}, {
            "SKILL.md", "checklists/workflow.md", "checklists/regression.md", "checklists/implementation.md",
            "references/evidence-policy.md", "references/deduplication.md",
            "references/incremental-review.md", "references/stop-conditions.md",
            "references/modeling.md", "references/extract.md"})
        for prefix, arms in (("", "rs"), ("final/", "tu")):
            saved = load(prefix+"scores")
            for prior, current in zip("pq", arms):
                self.assertEqual(saved[prior], legacy.old.read("scores")[prior])
                for run in saved[current]["runs"]:
                    self.assertGreater(min(run["input_tokens"],run["output_tokens"]), 0)
                    run.update(input_tokens=0, output_tokens=0)
                result = legacy.evaluate(current, lambda _:[])
                self.assertEqual(result, saved[current])
                self.assertEqual(len(result["runs"]), 3)
                self.assertFalse(result["level_drift"] or result["grade_drift"])
                for before, now in zip(saved[prior]["runs"], result["runs"], strict=True):
                    for key in ("counts","grades","levels","rates","chains","e3_source_prefix","clean_flagged"):
                        self.assertEqual(before.get(key), now.get(key), (current, key))

    def test_current_guides(self):
        for key, old in load("final/guides").items():
            name = "references/" + key + ".md"
            text = candidate.load("v2.1.1")[name].strip()
            current = json.loads((ROOT / "tests/v24eval/current/resources.json").read_bytes())
            self.assertEqual(current[name].strip(), (model_v21.SKILL/name).read_text("utf8").strip())
            self.assertEqual(text != old, key == "extract")
        self.assertEqual(prompts.packet("x1", True), prompts.packet("x1"))

    def test_new_models_and_limits(self):
        plans = model_v21.run()
        self.assertEqual(plans, load("paths"))
        data = {k:json.loads(v) for k,v in plans.items()}
        self.assertEqual(sum(len(r["dictionary"]["edges"]) for r in data.values()), 29)
        self.assertEqual(data["02"]["uncovered"], {"D":"guard"})
        self.assertEqual(data["02"]["paths"], [list("ABCAE")])
        self.assertEqual(data["03"]["assumptions"]["V001"], {"有票":True})
        self.assertEqual(data["05"]["stopped"], ["max_steps"])
        self.assertEqual(data["06"]["stopped"], ["max_paths"])
        self.assertTrue(all(r["executed"] is False for r in data.values()))
        for bad in ("", legacy.answer("x1").replace("@01","@02")):
            with self.assertRaises(ValueError):
                model_v21.tables(bad)


class Factorial21(unittest.TestCase):
    def test_blind_material_and_matched_order(self):
        for run in "123":
            all_rows = {}
            for arm in exp.ARMS:
                key = arm+run
                text = prompts.packet(key)
                rows = [line[:2] for line in text.splitlines() if line[:2].isdigit()]
                self.assertEqual(len(rows), 14)
                self.assertNotIn("labels/", text)
                self.assertEqual(text.count("候选路径（未经实测）"), 6 if arm in "cd" else 0)
                self.assertEqual("# 证据与定级" in text, arm in "bd")
                all_rows[arm] = tuple(rows)
            self.assertEqual(len(set(all_rows.values())), 1)
        with self.assertRaises(ValueError):
            prompts.packet("a4")

    def test_no_silent_packet_or_answer_replacement(self):
        with patch.object(exp, "reply", return_value="错卷"):
            with self.assertRaisesRegex(ValueError, "重新复核"):
                exp.evaluate(len)
        raw = exp.reply("a1", False)
        for text in (raw+raw, raw.partition("\n")[2], raw.replace("|D|","|?|",1)):
            with self.assertRaises(ValueError):
                exp.parse(text)

    def test_cost_and_quality(self):
        for pilot, size, report in ((True,12,"pilot-result"),(False,14,"final/result")):
            actual = exp.evaluate(len, pilot)
            expected = load(report)
            for arm, result in actual.items():
                self.assertEqual(result["drift"], expected[arm]["drift"])
                self.assertEqual(len(result["rows"]), size*3)
                for got, frozen in zip(result["rows"],expected[arm]["rows"], strict=True):
                    for k in got.keys()-{"cost"}:
                        self.assertEqual(got[k], frozen[k])
                    cost = frozen["cost"]
                    self.assertEqual(cost["total"], sum(cost[k] for k in exp.COSTS))
                    self.assertEqual(bool(cost["tool_output"]), arm in "cd" and int(got["id"]) <= 6)
                for n in "123":
                    measured = sum(t["cost"]["total"] for t in result["rows"] if t["run"]==arm+n)
                    raw = len(prompts.packet(arm+n,pilot,archived=True)) + len(exp.reply(arm+n,pilot))
                    if arm in "cd":
                        raw += len(prompts.packet("x1")) + len(legacy.answer("x1"))
                    self.assertEqual(measured, raw)
                self.assertEqual(exp.summarize(expected[arm]["rows"]), expected[arm]["summary"])
                if arm == "d":
                    self.assertEqual(result["summary"]["correct"],size*3)
                    self.assertEqual(result["summary"]["unsupported_e3"],0)

    def test_separate_grade_source_and_environment(self):
        gold = load("final/labels/gold")
        bad = exp.score(gold["13"], gold["08"][:7])
        self.assertTrue(bad["upgrade"] and bad["unsupported_e3"] and bad["false_alarm"])
        wrong = list(gold["08"][:7])
        wrong[4:6] = ["本轮实测","Linux"]
        changed = exp.score(gold["08"],wrong)
        self.assertEqual(changed["errors"],["source","environment"])
        self.assertTrue(changed["unsupported_e3"])
        self.assertFalse(changed["upgrade"])
        self.assertTrue(exp.score(gold["08"],gold["13"][:7])["missed"])

    def test_cost_percentiles_and_failed_attempts(self):
        self.assertEqual(exp.distribution(range(1,21)),dict(median=10.5,p95=19,total=210))
        trial = deepcopy(load("final/result")["a"]["rows"][:2])
        trial[0]["correct"] = False
        trial[0]["cost"]["retry"] += 55
        trial[0]["cost"]["total"] += 55
        self.assertEqual(exp.summarize(trial)["per_success"],sum(t["cost"]["total"] for t in trial))
        trial[1]["correct"] = False
        self.assertIsNone(exp.summarize(trial)["per_success"])


class Evidence21(unittest.TestCase):
    def setUp(self):
        self.gold = load("final/labels/gold")
        self.form = dict(reviewer="", date="", items=[
            dict(id=k, grade="", origin="", environment="", basis="") for k in self.gold])

    def test_unreviewed_and_conflicting(self):
        self.assertFalse(evidence_v21.validate(self.form,self.gold)["complete"])
        next(r for r in self.form["items"] if r["id"]=="08").update(
            grade="E1",origin="-",environment="-",basis="模拟意见")
        with self.assertRaises(ValueError):
            evidence_v21.validate(self.form,self.gold)
        self.form.update(reviewer="测试",date="2026-12-27")
        result = evidence_v21.validate(self.form,self.gold)
        self.assertEqual(set(result["conflicts"]), {"08"})
        self.assertEqual(result["reviewed"],1)
        self.assertEqual(len(result["pending"]),13)

    def test_complete_only_with_environment_and_unique_ids(self):
        self.form.update(reviewer="测试",date="2026-12-27")
        for row in self.form["items"]:
            ref = self.gold[row["id"]]
            row.update(grade=ref[2],origin=ref[4],environment=ref[5],basis="模拟")
        self.assertTrue(evidence_v21.validate(self.form,self.gold)["complete"])
        for bad in (dict(environment="-"),dict(id="01"),dict(origin="-"),dict(basis=" ")):
            form = deepcopy(self.form)
            next(r for r in form["items"] if r["id"]=="08").update(bad)
            with self.assertRaises(ValueError):
                evidence_v21.validate(form,self.gold)
