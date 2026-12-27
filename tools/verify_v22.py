"""V2.2 离线验收。保留历史题包和评分，不调用模型或用户业务台账。"""
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import audit_source22
import cli_cost22
import eval_v22
import receipt_cost22
import track_v22
import verify_v213 as old
from fixed_v22 import DATA
from packet_v212 import read
from verify_v21 import same


def ledger():
    total, evidence = old.ledger()
    ledger = read("baseline",DATA)
    same(ledger["sha256"],read("release",old.DATA)["sources"]["workspace"]["sha256"],"上版来源")
    cost = old.prior.previous.cost
    for case,outputs in ledger["ledger"].items():
        for label,expected in outputs.items():
            cmd,*args = label.split()
            result = cost.cli(cost.FIXTURES/"v2.1.3/project",cmd,case,
                              *(["F-001"] if cmd=="issue" else args))
            old.prior.previous.old.previous.verify(result,expected,label,version="2.1.3")
            total += 1
    same(total,112,"历史命令")
    return total,evidence


def snapshots(count):
    for path,actual in old.prior.previous.capture().items():
        dest = DATA/"operations.json" if path.name=="operations.json" else (
            TOOLS/path.name.replace("2.1.1","2.2.0"))
        same(actual,json.loads(dest.read_bytes()),dest.name)
    same(old.fixed.old.resources(),read("resources",DATA),"定稿资源")
    same(audit_source22.collect(),read("paths",DATA),"模型与完整路径")
    same(cli_cost22.measure(count),read("cli-cost",DATA),"长文本实际 CLI 输出")
    same(receipt_cost22.collect(count),read("receipts",DATA),"短回执")
    prompts = read("route-cases",DATA.parent/"fixtures")
    for run in read("triggers",DATA)["runs"]:
        same(sorted(run["order"]), list(range(1,len(prompts)+1)), "触发题序")
        expected = "".join("1" if prompts[i-1]["owner"]=="structured-review" else "0" for i in run["order"])
        same(run["answer"],expected,"手动入口和相邻技能边界")
    routes = read("context-v2.2.0",TOOLS)["routes"]
    for name,cap in [("文字首审",1050),("标准流程（需反证和归并）",1800),("深度原型与流程（含裁决）",3000),
                     ("从原文提取并核对路径",2350),("复审流程（查台账）",2500),("复审流程（含事件写入）",4500)]:
        if routes[name]["tokens"]>cap:
            raise ValueError(name+"超出 T63 预算")
    pairs = read("receipts",DATA)["writes"]
    for name in ("preview","record"):
        if pairs["short_"+name]*100 > pairs[name]*40:
            raise ValueError(name+" 回执缩减未达 60%")


def studies(encode,count):
    saved = old.replay(encode,count)
    same(old.benchmark_v213.collect(count),read("paths",old.DATA),"原路径与短包")
    for folder in (old.DATA,old.FINAL):
        old.compare(encode,saved,folder)
        summary, rows = old.eval_v213.scores(count,folder)
        same(summary,read("result",folder),"历史留出")
        same(rows,read("rows",folder),"历史逐题")
    for folder in (DATA/"initial",DATA/"candidate",DATA):
        hits = old.compare(encode,saved,folder)
    results,rows = eval_v22.scores(count)
    same(results,read("result",DATA),"按需建模计分与成本")
    same(rows,read("rows",DATA),"逐题记录")
    for candidate,base in (("h",read("result",old.FINAL)["arms"]["t"]),("t",results["arms"]["o"])):
        scores = results["arms"][candidate]["summary"]
        for field in ("success","proven","hit","grade_ok","missed","false_alarm"):
            same(scores[field],base["summary"][field],candidate+" 首轮质量 "+field)
        if scores["cold"]["per_success"]>800:
            raise ValueError(candidate+" 首次建模超出预算")
    return hits,{a:b["summary"]["success"] for a,b in results["arms"].items()}


def verify():
    encode = old.prior.trial.encoder()
    def count(text):
        return len(encode(text))
    history,evidence = ledger()
    snapshots(count)
    hits,success = studies(encode,count)
    tracking = track_v22.summarize(read("tracking",DATA))
    return dict(history=history,hits=hits,success=success,evidence=evidence,tracking=tracking)


if __name__ == "__main__":
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
