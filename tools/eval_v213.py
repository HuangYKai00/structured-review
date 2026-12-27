"""按冻结流程核对新旧路径、计分和展示成本，严禁以同题重复扩大样本。"""
from hashlib import sha256
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v212 as old
import packet_v213 as q
import study_v213 as s
from cases_v212 import bits, edges, replay, solve
from model_v212 import answer, split_lines
from packet_v212 import read, DATA as BEFORE
from study_v213 import DATA
from fixed_v213 import same


def hashed(text):
    return sha256(text.encode()).hexdigest()


def inputs(key, count, receipts):
    if key[0] == "b":
        return {}, {}
    role = ("x" if key[0] == "d" else "l") + key[1]
    source = s.extract(role)
    raw = answer(role, DATA)
    replies = q.extractions(key)
    rows = {line[:2]:line for line in source.splitlines() if line[:2].isdigit() and "【流程】" in line}
    same(set(rows), set(replies), "提取题号")
    receipts[role] = dict(input=hashed(source), output=hashed(raw))
    return old.allocate(rows, count(source), count), old.allocate(replies, count(raw), count)


def check_graphs(key, gold, plans):
    # 校验独立提取，允许局部图略去与恢复无关的分支。出题端不读取金标。
    details = {}
    extra = q.extractions(key)
    for case in s.order(key[1]):
        k = case["id"]
        if k not in plans:
            continue
        truth = gold[k]
        if "error" in plans[k]:
            details[k] = {"error":plans[k]["error"]}
            continue
        model = q.model_for(case, extra)
        payload = plans[k]["payload"]
        values = truth["values"]
        graph = edges(truth["edges"])
        exact = True
        if k in extra:
            _, start, text = extra[k].split("|")
            extracted = edges(text)
            exact = start == truth["start"] and all(graph.get(i)==v for i,v in extracted.items())
            values, _ = solve(start, extracted, truth["target"], truth["bad"])
        proof = [r for r in payload["paths"] if replay(truth, r)]
        details[k] = dict(edges=len(model["edges"]), original=len(graph), exact=exact,
                          same_values=values == truth["values"], defect=bool(truth["shortest"]),
                          shortest=any(len(r)==len(truth["shortest"]) for r in proof),
                          visible=old.visible(truth, {"packed":payload}),
                          stopped=payload.get("stopped", []))
    return details


def run(key, gold, count, receipts, folder):
    plans = q.plans(key)
    raw, prompt = answer(key, DATA if key[0]=="d" else folder), q.packet(key, folder)
    receipts[key] = dict(input=hashed(prompt), output=hashed(raw))
    answers = split_lines(raw, gold)
    same(set(answers), set(gold), "答卷题号")
    head, body = q.parts(key, folder=folder)
    _, shown = q.parts(key, plans, folder)
    original = "\n".join([head, *body.values()])+"\n"
    base = old.allocate(body, count(original), count)
    cand = {k:count(shown[k]+"\n")-count(text+"\n") for k,text in body.items()}
    if plans:
        cand[min(plans)] += count(prompt)-sum(cand.values())-sum(base.values())
    ext_in, ext_out = inputs(key, count, receipts)
    output = old.allocate(answers, count(raw), count)
    rows = []
    for case in s.order(key[1]):
        k = case["id"]
        judged = old.judge(gold[k], answers[k])
        cost = dict(review=base[k], tool=cand[k], answer=output[k], retry=0,
                    extract_in=ext_in.get(k,0), extract_out=ext_out.get(k,0))
        cost["cold"] = sum(cost.values())
        cost["warm"] = cost["cold"]-cost["extract_in"]-cost["extract_out"]
        judged.update(id=k, run=key, cost=cost, modeled=k in plans, route=q.route(s.signals(case)),
                      stage="通过" if judged["success"] else "依据" if judged["fields"] else "判定")
        rows.append(judged)
    same(sum(r["cost"]["warm"] for r in rows), count(prompt)+count(raw), "收发守恒")
    return rows, check_graphs(key, gold, plans)


def scores(count, folder=DATA/"final"):
    for name, expected in read("frozen", DATA).items():
        same(sha256((DATA/name).read_bytes()).hexdigest(),expected,name)
    gold = read("labels/gold", DATA)
    same(s.build(), (read("cases", DATA), gold), "制题和穷举")
    receipts, graphs, arms, rows = {}, {}, {}, {}
    for arm in "bdt":
        rows[arm] = []
        for n in "123":
            key = arm + n
            judged, graphs[key] = run(key, gold, count, receipts, folder)
            rows[arm].extend(judged)
        arms[arm] = old.measures(rows[arm])
        arms[arm]["flow"] = old.summarize([r for r in rows[arm] if r["group"] != "原文核实"])
    paired = {a+"-"+b: {metric:old.compare(arms[b], arms[a], metric)
                         for metric in ("hit", "proven", "success")}
              for a,b in ("db", "tb", "td")}
    return dict(arms=arms, paired=paired, receipts=receipts, graphs=graphs), rows


if __name__ == "__main__":
    encode = old.encoder()
    result, rows = scores(lambda text:len(encode(text)))
    same(result, read("result", DATA/"final"), "新题得分及摘要")
    same(rows, read("rows", DATA/"final"), "新题逐项判定")
    print(json.dumps({a:s["summary"] for a,s in result["arms"].items()},ensure_ascii=False,indent=2))
