"""V2.1.3 离线验收。复算原答卷和新对照，验证旧命令、预算、短包和算法差异。"""
from hashlib import sha256
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0,str(TOOLS))
import benchmark_v213
import eval_v213
import fixed_v213 as fixed
import verify_v212 as prior
from packet_v212 import read, DATA as BEFORE
from fixed_v213 import DATA, FINAL
from verify_v21 import same


def ledger():
    history = prior.previous.historical()
    count = history["history_outputs"] + prior.verify_ledger()
    ledger = read("baseline", DATA)
    same(ledger["sha256"], read("release",BEFORE)["sources"]["workspace"]["sha256"], "前版来源")
    for name, checks in ledger["ledger"].items():
        for label, expected in checks.items():
            command, *args = label.split()
            cost = prior.previous.cost
            result = cost.cli(cost.FIXTURES/"v2.1.2/project", command, name,
                              *(["F-001"] if command=="issue" else args))
            prior.previous.old.previous.verify(result,expected,label,version="2.1.2")
            count += 1
    same(count,104,"历史输出数量")
    return count, history["evidence"]


def snapshots():
    for path, actual in prior.previous.capture().items():
        dest = DATA / "operations.json" if path.name == "operations.json" else (
            TOOLS / path.name.replace("2.1.1","2.1.3"))
        same(actual,json.loads(dest.read_bytes()),dest.name)
    same(fixed.old.resources(),read("resources",FINAL),"定稿题包与运行指南")
    same(read("frozen",FINAL),dict(resources=sha256((FINAL/"resources.json").read_bytes()).hexdigest(),
                                   protocol=sha256((DATA/"frozen.json").read_bytes()).hexdigest()),"定稿摘要")


def replay(encode, count):
    saved = {a:prior.fixed.evaluate(a,encode) for a in "vwyz"}
    same(saved,read("fixed/scores",BEFORE),"V2.1.1 与 V2.1.2 固定题")
    prior.verify_comparison(saved)
    for label, folder in [("pilot", BEFORE/"pilot"), ("holdout", BEFORE), ("stress", BEFORE/"stress")]:
        stats, rows = prior.trial.evaluate(count,label=="pilot",label=="stress")
        same(stats,read("result",folder),label+" 历史统计")
        same(rows,read("rows",folder),label+" 历史逐题评分")
    same(prior.overlap.collect(),read("overlap",BEFORE),"历史候选重合")
    return saved


def compare(encode, saved, folder):
    scores = {a:fixed.evaluate(a, encode, folder) for a in "fg"}
    same(scores,read("fixed/scores",folder),"新版逐题评分")
    for a,b in ("yf","zg"):
        for prev,now in zip(saved[a]["runs"], scores[b]["runs"], strict=True):
            for field in ("counts","grades","levels","chains","deviations","clean_flagged","e3_source_prefix"):
                same(now.get(field),prev.get(field),"保持固定集质量 "+field)
    runs = scores["g"]["runs"]
    inputs = sum(r["input_tokens"] for r in runs)
    total = inputs + sum(r["output_tokens"] for r in runs)
    if inputs*100 > 9128*108*3 or total*100 > 10022*110*3:
        raise ValueError("T46 专项预算超限")
    return [sum(r["counts"]["hit"] for r in pair)
            for pair in zip(scores["f"]["runs"],runs,strict=True)]


def verify():
    encode = prior.trial.encoder()
    def count(text):
        return len(encode(text))
    history, evidence = ledger()
    snapshots()
    saved = replay(encode, count)
    same(benchmark_v213.collect(count),read("paths",DATA),"同题路径与真实短包")
    runs = {}
    for name, folder in [("initial", DATA), ("final", FINAL)]:
        hits = compare(encode, saved, folder)
        result, rows = eval_v213.scores(count,folder)
        same(result,read("result",folder),name+" 留出统计")
        same(rows,read("rows",folder),name+" 留出逐题")
        runs[name] = dict(hits=hits, studies={a:g["summary"]["success"] for a,g in result["arms"].items()})
    return dict(history=history, trials=runs, evidence=evidence)


if __name__ == "__main__":
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
