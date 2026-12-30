"""停修重开、独立复审和条件发布的契约测试。"""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "structured-review/scripts"))
from holdout import holdout
from restart import restart


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.rule = "F-1"
        self.basis = "已确认的一次动作保存一次"
        self.baseline = "a"*64
        self.version = "b"*64
        groups = {"计数": {"forward": ["完成"], "reverse": ["完成"], "history": [], "probes": ["重复"]}}
        normal, probe = "计数/完成/正常", "计数/完成/重复"
        roots = {self.rule: {"contract": self.basis, "members": [normal, probe]}}

        def audit_payload(scope, records):
            rounds, panels = [], []
            for name, version, status, attempted in records:
                rounds.append(dict(
                    scope=scope, version=version, review=name, trial=dict(probe=name+"输入顺序",evidence=name+"日志"),
                    views={k: name+k+"读回" for k in ("forward", "reverse", "failure", "challenge")},
                    results={normal: ["pass", name+"对照"], probe: [status, name+"复现"]},
                    open=[], gaps=[], attempted=[probe] if attempted else [],
                ))
                panels.append([
                    dict(version=version, reviewer="甲", evidence=name+"正查", found=[probe] if status=="fail" else []),
                    dict(version=version, reviewer="乙", evidence=name+"反查", found=[]),
                ])
            return dict(experiment=dict(scope=scope, groups=groups, rounds=rounds), roots=deepcopy(roots), panels=panels)

        prior = audit_payload("计数", [
            ("R1","1"*64,"fail",False),("R2","2"*64,"fail",True),("R3",self.baseline,"fail",True),
        ])
        current = audit_payload("完整计时", [
            ("T1",self.version,"pass",False),("T2",self.version,"pass",False),
        ])
        self.day = "2026-01-01T"
        time = lambda minute: f"{self.day}10:{minute:02}:00+08:00"
        suite = dict(author="甲", project="番茄钟", baseline=self.baseline, nonce="a"*64,
                     files={"test.cjs":"c"*64}, cases=["并行"])
        commit = holdout(dict(action="seal", data=suite))
        revealed = dict(action="reveal", data=dict(
            sealed=dict(commit=commit, time=time(2), witness="主审"),
            frozen=dict(version=self.version, time=time(4), repair=True, repairer="主审"),
            reveal=dict(suite=suite, version=self.version, time=time(7), runner="甲",
                        results={"并行":{"status":"pass","evidence":"重启读回 2"}}),
        ))
        scans = {s: dict(entries=["结算"], evidence=s+" 定位") for s in ("requirements","dispatch","effects")}
        inventory = dict(version=self.version,anchors={self.rule:dict(version=self.version,entries=["结算"],previous=[],evidence="结算调度记录")},
                         rules={self.rule:dict(basis=self.basis, sources=scans, entries={"结算":dict(
                             location="提交处理器", normal=["顺序"], counter=["同时"], excluded="")})},
                         results={f"F-1/结算/{k}":dict(version=self.version,status="pass",evidence=k+"记录")
                                  for k in ("顺序","同时")})
        self.data = dict(prior=prior,
                         restart=dict(project="番茄钟", scope="完整计时", baseline=self.baseline,
                                      authorization=dict(time=time(1), evidence="用户要求重新设计写回"),
                                      began=time(3), changes={self.rule:dict(constraint=self.basis,
                                          before="旧基数覆盖", replacement="每次持久记录", evidence="同时、重载")},
                                      ),
                         candidate=dict(attempt=current, reviews=[
                             dict(id="T1",time=time(8),evidence="一套运行证据"),
                             dict(id="T2",time=time(9),evidence="另一套运行证据"),
                         ]),
                         holdouts=[revealed], coverage=inventory)

    def test_ready_with_two_clean_runs(self):
        out = restart(self.data)
        self.assertTrue(out["ready"])
        self.assertEqual(out["previous_stop"], [self.rule, "计数/完成/重复"])

    def test_cannot_release_if_either_gate_fails(self):
        copy = deepcopy(self.data)
        copy["coverage"]["results"].pop("F-1/结算/同时")
        self.assertFalse(restart(copy)["ready"])
        copy = deepcopy(self.data)
        copy["holdouts"][0]["data"]["reveal"]["results"]["并行"]["status"] = "fail"
        self.assertFalse(restart(copy)["ready"])
        attempt = self.data["candidate"]["attempt"]
        attempt["experiment"]["rounds"].pop()
        attempt["panels"].pop()
        self.data["candidate"]["reviews"].pop()
        self.assertFalse(restart(self.data)["ready"])

    def test_commit_later_than_repair_refused(self):
        self.data["holdouts"][0]["data"]["sealed"]["time"] = self.day+"10:03:30+08:00"
        with self.assertRaises(ValueError):
            restart(self.data)

    def test_interim_requires_new_commit_on_the_immediate_candidate(self):
        first = deepcopy(self.data["holdouts"][0])
        first["data"]["reveal"]["results"]["并行"]["status"] = "fail"
        next_version = "d"*64
        next_began = self.day+"10:12:00+08:00"
        self.data["interim"] = [dict(holdout=first, next_began=next_began)]
        second = self.data["holdouts"][0]["data"]
        second["reveal"]["suite"]["baseline"] = self.version
        second["sealed"]["commit"] = holdout(dict(action="seal", data=second["reveal"]["suite"]))
        second["sealed"]["time"] = self.day+"10:11:00+08:00"
        second["frozen"].update(version=next_version,time=self.day+"10:13:00+08:00")
        second["reveal"].update(version=next_version,time=self.day+"10:14:00+08:00")
        attempt = self.data["candidate"]["attempt"]
        for index,(round_,panels) in enumerate(zip(attempt["experiment"]["rounds"],attempt["panels"])):
            round_["version"] = next_version
            for panel in panels:panel["version"] = next_version
            self.data["candidate"]["reviews"][index]["time"] = self.day+f"10:{15+index:02}:00+08:00"
        self.data["coverage"]["version"] = next_version
        self.data["coverage"]["anchors"][self.rule]["version"]=next_version
        for value in self.data["coverage"]["results"].values():value["version"] = next_version
        with self.assertRaisesRegex(ValueError,'揭晓'):
            restart(self.data)
        second["reveal"]["suite"].update(files={"new.cjs":"f"*64},cases=["切换页面"])
        second["reveal"]["results"]={"切换页面":second["reveal"]["results"].pop("并行")}
        second["sealed"]["commit"] = holdout(dict(action="seal", data=second["reveal"]["suite"]))
        self.assertTrue(restart(self.data)["ready"])
        first["data"]["reveal"]["results"]["并行"]["status"] = "pass"
        with self.assertRaises(ValueError):
            restart(self.data)
        self.data["interim"][0]["finding"] = dict(id="F-1", version=self.version,
                                                   time=self.day+"10:08:00+08:00", evidence="独立复审失败")
        self.assertTrue(restart(self.data)["ready"])
        self.data["interim"][0]["next_began"] = self.day+"10:06:00+08:00"
        with self.assertRaises(ValueError):
            restart(self.data)

    def test_no_relabel_or_constraint_change(self):
        self.data["restart"]["changes"][self.rule]["constraint"] = "可重复"
        with self.assertRaises(ValueError):
            restart(self.data)

    def test_no_resume_without_real_history(self):
        self.data["prior"]["experiment"]["rounds"] = []
        self.data["prior"]["panels"] = []
        with self.assertRaises(ValueError):
            restart(self.data)


if __name__ == "__main__":
    unittest.main()
