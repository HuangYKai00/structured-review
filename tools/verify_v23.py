"""T65–T80 全量离线复算。仅在开发环境执行，不为旧台账补字段。"""
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import verify_v22 as prior
import budget23
import compat23
import long_cost23
import recheck23
import trials23_score
from fixed_v23 import DATA
from packet_v212 import read
from verify_v21 import same

BASE = DATA.parents[1]


def snapshots(count):
    for file,actual in prior.old.prior.previous.capture().items():
        dest = DATA.parent/file.name if file.name=="operations.json" else TOOLS/file.name.replace("2.1.1","2.3.0")
        same(actual,json.loads(dest.read_bytes()),dest.name)
    same(prior.old.fixed.old.resources(),read("resources",DATA),"定稿指南")
    for version,ref in [("2.2.1",prior.DATA),("2.2.2",prior.DATA),("2.2.3",DATA.parent/"candidate")]:
        for key in ("f1","f2","f3","g1","g2","g3"):
            packet = prior.old.fixed.packet
            same(packet(key,BASE/("v"+version)),packet(key,ref),"配对题包正文")
    same(prior.audit_source22.collect(),read("paths",prior.DATA),"受控文本与路径")
    same(prior.cli_cost22.measure(count),read("cli-cost",prior.DATA),"旧命令计费")
    same(prior.receipt_cost22.collect(count,version="v2.1.3"),read("receipts",prior.DATA),"历史回执")
    routes = read("context-v2.3.0",TOOLS)["routes"]
    for route,cap in [("文字首审",1050),("标准流程（需反证和归并）",1800),("深度原型与流程（含裁决）",3000),
                      ("从原文提取并核对路径",2350),("复审流程（查台账）",2500),("复审流程（含事件写入）",4500)]:
        if routes[route]["tokens"] > cap:
            raise ValueError(route+" 超限")
    budget = budget23.measure(TOOLS.parent/"structured-review","2.3.0")
    same(budget,read("budget",BASE)["stages"]["2.3.0"],"模块预算")
    return budget


def ratings():
    prompts = read("route-cases",BASE.parent/"fixtures")
    for run in read("triggers",BASE)["runs"]:
        same(sorted(run["order"]),list(range(1,len(prompts)+1)),"触发题序")
        expected = "".join(str(int(prompts[i-1]["owner"]=="structured-review")) for i in run["order"])
        same(expected,run["answer"],"触发边界")
    scores = read("static",BASE)
    for run in scores["runs"]:
        if run["version"].endswith(("-rc","-audit")):
            continue
        frozen = read("budget",BASE)["stages"][run["version"]]
        same(frozen["deferred"],run["plugin_eval"]["deferred"],"逐项相加与评估工具一致")
    same(scores["runs"][-1]["sha256"],read("release",BASE)["sources"]["workspace"]["sha256"],"受评包")
    return {key:sorted(map(sum,scores["judges"][key]))[1] for key in ("before","candidate","after")}


def verify():
    encode = prior.old.prior.trial.encoder()
    def count(s):
        return len(encode(s))
    ledgers = compat23.verify()
    old_count,_ = prior.ledger()
    same(old_count,112,"再核原旧版基线")
    old_hits,old_success = prior.studies(encode,count)
    budget = snapshots(count)
    labs = prior.old.compare(encode,read("fixed/scores",prior.old.BEFORE),DATA)
    same(labs,old_hits,"同题三轮命中")
    stats = trials23_score.evaluation("abcd",count)
    same(stats,read("trial/result",BASE),"四组逐轮答卷")
    costs = long_cost23.compare()
    same(costs,read("long-cost",BASE),"长文 CLI 计量")
    same(costs["differences"],[],"实际输出与盲测投影")
    tracking = prior.track_v22.summarize(read("tracking",BASE),target="2.2.1")
    final = prior.track_v22.summarize(read("tracking-final",BASE),target="2.3.0")
    repeated = recheck23.scores(count)
    same(repeated,read("recheck",DATA),"迁移、压力与简写")
    for key,expected in (("h",60),("t",36)):
        same(repeated[key]["success"],expected,"原始题面三轮")
    return dict(ledgers=ledgers["history"],copied=ledgers["appended"],fixed=labs,prior=old_success,
                trials={a:v["summary"]["success"] for a,v in stats["arms"].items()},
                cli=costs["checked"],budget=budget["deferred"],tracking=tracking,final=final,judges=ratings(),
                repeated={k:v["success"] for k,v in repeated.items()})


if __name__ == "__main__":
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
