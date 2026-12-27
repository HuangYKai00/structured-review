"""离线重放三套试验、52 题新旧答卷及历史兼容，词表来自开发环境。"""
import json
from pathlib import Path
import sys

TOOLS=Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import eval_v212 as trial
import fixed_v212 as fixed
import overlap_v212 as overlap
import packet_v212 as p
import verify_v211 as previous
from verify_v21 import same


def verify_ledger():
    ledger=p.read("baseline")
    same(ledger["sha256"],fixed.old.load("release")["sources"]["workspace"]["sha256"],"基线来源")
    count=0
    for case,checks in ledger["ledger"].items():
        for label,pair in checks.items():
            command,*args=label.split()
            text=previous.cost.cli(previous.cost.FIXTURES/"v2.1.1/project",command,case,
                                   *(["F-001"] if command=="issue" else args))
            previous.old.previous.verify(text,pair,label,version="2.1.1")
            count+=1
    same(count,8,"原版命令数")
    return count


def verify_comparison(scores):
    # 固定集和新增留出集不混算，三轮专业题成本用整数比较以免边界舍入。
    for old, new in [("v", "y"), ("w", "z")]:
        for a, b in zip(scores[old]["runs"], scores[new]["runs"], strict=True):
            for k in ("counts", "input_tokens", "grade_errors", "clean_flagged", "deviations"):
                same(b[k], a[k], "固定对照 " + k)
        for k in ("grade_drift", "level_drift"):
            same(scores[new][k], scores[old][k], "跨轮一致性 " + k)
    runs = scores["z"]["runs"]
    same(len(runs), 3, "专项轮数")
    inputs = sum(r["input_tokens"] for r in runs)
    total = inputs + sum(r["output_tokens"] for r in runs)
    if inputs * 100 > 9128 * 108 * len(runs) or total * 100 > 10022 * 110 * len(runs):
        raise ValueError("T46 专项预算超限")


def verify():
    fixed.check_live()
    encode=trial.encoder()
    prior=previous.historical()
    history=prior["history_outputs"]+verify_ledger()
    for path,actual in previous.capture().items():
        if path.name=="context-v2.1.1.json":
            same(actual["routes"],json.loads(path.read_bytes())["routes"],"加载场景")
            path=TOOLS/"context-v2.1.2.json"
        same(actual,json.loads(path.read_bytes()),path.name)
    scores={a:fixed.evaluate(a,encode) for a in "vwyz"}
    same(scores,json.loads((fixed.FIXED/"scores.json").read_bytes()),"原 52 题逐轮结果")
    verify_comparison(scores)
    for k,v in p.documents().items():
        name = "evidence-policy" if k=="evidence" else k
        same(v,(previous.cost.SKILL/"references"/(name+".md")).read_text("utf8").strip(),name)
    studies={}
    for label,folder in [("pilot",p.DATA/"pilot"),("holdout",p.DATA),("stress",p.DATA/"stress")]:
        stats,rows=trial.evaluate(lambda s:len(encode(s)),label=="pilot",label=="stress")
        same(stats,p.read("result",folder),label+" 统计与冻结凭证")
        same(rows,p.read("rows",folder),label+" 逐题成本与评分")
        studies[label]={a:[s["summary"]["success"],s["summary"]["tasks"]] for a,s in stats["arms"].items()}
    same(overlap.collect(), p.read("overlap"), "候选反例与原答卷重合情况")
    return dict(history=history,studies=studies,evidence=prior["evidence"],
                original={a:[r["counts"]["hit"] for r in score["runs"]] for a,score in scores.items()})


if __name__=="__main__":
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
