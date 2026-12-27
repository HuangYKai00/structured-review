"""V2.1.2 试验的正负对照。独立于外部模型、浏览器和分词器。"""
import unittest
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import cases_v212 as oracle
import eval_v212 as trial
import model_v212 as models
import packet_v212 as packet
import packet_v21
import fixed_v212 as fixed
from unittest.mock import patch


class PacketTests(unittest.TestCase):
    def test_legacy_shuffles_label_by_id_not_position(self):
        for n in "123":
            for arm in "abcd":
                text=packet_v21.packet(arm+n)
                self.assertNotIn("前六题",text)
                self.assertIn("前六题",packet_v21.packet(arm+n,archived=True))
                ids=[row[:2] for row in text.splitlines() if row[:2].isdigit()]
                self.assertNotEqual(set(ids[:6]),set(ids for ids in ("01","02","03","04","05","06")))
                self.assertEqual(len(ids),14)
                for k in ids:
                    self.assertIn(k+("【流程】" if int(k)<=6 else "【证据】"),text)

    def test_materials_are_matched_without_labels(self):
        base=packet.read("cases")
        self.assertEqual(len(base),60)
        self.assertEqual(sum(map(packet.route,base)),29)
        self.assertEqual(set(base[0]),{"kind","rule","source","id"})
        for n in "123":
            order=[c["id"] for c in packet.order(packet.DATA,int(n))]
            for arm,total in zip("abcde",(0,0,48,48,29),strict=True):
                head,body=packet.parts(arm+n)
                self.assertEqual(list(body),order)
                self.assertEqual(sum(" 候选链 " in s for s in body.values()),total)
                self.assertEqual("# 证据与定级" in head,arm in "bde")
                for case in base:
                    self.assertEqual(body[case["id"]].partition(" 候选链 ")[0],packet.prompt_row(case))
            extract=packet.packet("x"+n)
            self.assertNotIn(" 核对：",extract)
            self.assertNotIn("禁例",extract)
            self.assertEqual(extract.count("【流程】"),48)

    def test_path_projection_does_not_depend_on_gold(self):
        orig = packet.read
        def visible(name,*args):
            self.assertIn(name,("cases","guides","paths/1"))
            return orig(name,*args)
        with patch.object(packet,"read",side_effect=visible):
            self.assertIn("候选链",packet.packet("d1"))
            self.assertEqual(models.generate(1),orig("paths/1"))


class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.labels=packet.read("pilot/labels/gold")

    def test_equivalent_chains_not_string_matching(self):
        g=self.labels["61"]
        self.assertTrue(oracle.replay(g,"ABCDEFG"))
        self.assertTrue(oracle.replay(g,"ABCDBFG"))
        for answer in ("ABFG","XYZ","ABCDEF","ABCDEG","A"*25):
            row=trial.judge(g,"61|P2|E2|1|"+answer)
            self.assertTrue(row["fields"] and row["hit"])
            self.assertFalse(row["reason"] or row["proven"] or row["success"])

    def test_safe_proof_is_complete_and_order_independent(self):
        g=packet.read("stress/labels/gold")["78"]
        self.assertTrue(trial.judge(g,"78|N|-|0|a1b1,a0b1,a0b0")["success"])
        for v in ("a1b1","a1b1,a1b1,a0b0","a0b1,a1b0,a0b0","安全"):
            self.assertFalse(trial.judge(g,"78|N|-|0|"+v)["success"])
        self.assertTrue(trial.judge(g,"78|P2|E3|1|ABCDE")["unsupported_e3"])

    def test_evidence_gaps_and_no_credit_for_empty_explanations(self):
        label=self.labels["66"]
        self.assertTrue(trial.judge(label,"66|R|E1|1|B/环境不符")["success"])
        for text in ["C/环境不符","B/对象不符","", "已核对", "B/环境不符|额外列"]:
            self.assertFalse(trial.judge(label,"66|R|E1|1|"+text)["success"])
        self.assertTrue(trial.judge(label,"66|P2|E3|1|B/符合")["false_alarm"])
        self.assertTrue(trial.judge(self.labels["61"],"")["missed"])

    def test_unknown_initial_and_condition_before_write(self):
        graph=oracle.edges("A01:x1>x0 B19:>x1")
        self.assertEqual(oracle.solve("x?",graph,"B","x0"),(["x0"],"AB"))
        self.assertEqual(oracle.solve("x?",graph,"A","x0"),(["x1"],""))
        with self.assertRaises(ValueError):
            oracle.solve("x0",graph,"B","x0")

    def test_edge_coverage_does_not_prove_violation(self):
        g=self.labels["61"]
        self.assertFalse(trial.visible(g,dict(packed=dict(paths=[list("ABFG")]))))
        self.assertTrue(trial.visible(g,dict(packed=dict(paths=[list("ABCDBFG")]))))
        self.assertIsNone(trial.visible(self.labels["62"],{}))

    def test_duplicate_rows_rejected_and_errors_preserved(self):
        with self.assertRaises(ValueError):
            models.split_lines("01|Y\n01|N",{"01"})
        with self.assertRaises(ValueError):
            models.split_lines("02|N",{"01"})
        with patch.object(models,"answer",return_value="61|a0|A01:>a1 A12:>"):
            out=models.generate(1,packet.DATA/"pilot")
            self.assertTrue(all("error" in item and "提取失败" in item["view"] for item in out.values()))


class MetricsTests(unittest.TestCase):
    def test_aggregate_cost_per_hit_and_paired_discordance(self):
        def arm(a,b,total):
            return dict(cases={"1":dict(hit=a),"2":dict(hit=b)},
                        summary=dict(cold=dict(total=total),warm=dict(total=total)))
        out=trial.compare(arm(2,1,100),arm(1,3,160),"hit")
        self.assertEqual((out["gains"],out["losses"]),(["2"],["1"]))
        self.assertIsNone(out["cold"]["per_net_gain"])
        self.assertEqual(out["cold"]["per_gross_gain"],20)
        self.assertEqual(trial.dist([1,3,7],2)["per_success"],5.5)
        self.assertIsNone(trial.dist([10],0)["per_success"])

    def test_replay_semantics_and_all_receipts(self):
        for pilot,stress,folder in [(True,False,"pilot"),(False,False,""),(False,True,"stress")]:
            root=packet.DATA/folder
            result,rows=trial.evaluate(len,pilot,stress)
            expected=packet.read("result",root)
            self.assertEqual(result["receipts"],expected["receipts"])
            self.assertEqual(result["extraction"],expected["extraction"])
            originals=packet.read("rows",root)
            for arm,items in rows.items():
                for row,old in zip(items,originals[arm],strict=True):
                    self.assertEqual({k:v for k,v in row.items() if k!="cost"},
                                     {k:v for k,v in old.items() if k!="cost"})
                    charge=old["cost"]
                    self.assertEqual(charge["cold"],charge["warm"]+charge["extract_in"]+charge["extract_out"])
                    self.assertEqual(charge["warm"],sum(charge[k] for k in ["answer","review","tool","retry"]))
                for run in result["arms"][arm]["run"]:
                    batch=[r["cost"] for r in items if r["run"]==run]
                    total=len(packet.packet(run,root))+len(models.answer(run,root))
                    self.assertEqual(sum(r["warm"] for r in batch),total)
                    if arm in "cd":
                        extraction="x"+run[1]
                        total+=len(packet.packet(extraction,root))+len(models.answer(extraction,root))
                        self.assertEqual(sum(r["cold"] for r in batch),total)

    def test_fixed_set_new_responses_and_old_baseline(self):
        saved=json.loads((fixed.FIXED/"scores.json").read_bytes())
        for older,new in (("v","y"),("w","z")):
            self.assertEqual(saved[older],fixed.old.load("scores")[older])
            group=saved[new]
            for r in group["runs"]:
                r.update(input_tokens=0,output_tokens=0)
            self.assertEqual(group,fixed.evaluate(new,lambda _:[]))
            self.assertFalse(group["grade_drift"] or group["level_drift"])
            for r in group["runs"]:
                self.assertFalse(r["deviations"] or r["grade_errors"] or r["clean_flagged"])
                self.assertTrue(all(r.get("chains",{}).values()))
