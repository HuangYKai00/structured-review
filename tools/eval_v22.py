"""独立盲测返卷逐题核验。按真实收发文本计量，建模成本只收一次。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v212 as old
import packet_v22 as q
from eval_v213 import hashed
from fixed_v213 import same
from model_v212 import answer, split_lines
from packet_v212 import read


def run(key, count, receipts):
    arm,n = key
    folder = q.corpus(arm)
    gold = read("labels/gold",folder)
    candidates = q.plans(key)
    head,body = q.parts(key,{})
    _,shown = q.parts(key,candidates)
    prompt = q.packet(key)
    raw = answer(key,q.DATA)
    replies = split_lines(raw,gold)
    same(set(replies), set(gold), "题号")
    receipts[key] = dict(input=hashed(prompt),output=hashed(raw))
    base = old.allocate(body,count("\n".join([head,*body.values()])+"\n"),count)
    output = old.allocate(replies,count(raw),count)
    tool = {k:count(shown[k]+"\n")-count(body[k]+"\n") for k in body}
    if candidates:
        tool[min(candidates)] += count(prompt)-sum(base.values())-sum(tool.values())
    # 旧版按三轮真实独立提取计费。新版完整原文已计入审查输入，本地直接解析。
    ext_in,ext_out = old.extraction_cost(folder,n,set(candidates),count) if arm=="o" else ({},{})
    rows = []
    for case in q.order(key):
        k = case["id"]
        result = old.judge(gold[k],replies[k])
        cost = dict(review=base[k],tool=tool[k],answer=output[k],retry=0,
                    extract_in=ext_in.get(k,0),extract_out=ext_out.get(k,0))
        cost["cold"] = sum(cost.values())
        cost["warm"] = cost["cold"]-cost["extract_in"]-cost["extract_out"]
        mode = q.prior.route(q.prior.signals(case)) if arm in "rh" else "deep"
        stage = "通过" if result["success"] else "依据" if result["fields"] else "判定"
        rows.append(dict(result,id=k,run=key,cost=cost,modeled=k in candidates,route=mode,stage=stage))
    same(sum(r["cost"]["warm"] for r in rows),count(prompt)+count(raw),"收发成本")
    return rows


def scores(count):
    receipts,arms,rows = {},{},{}
    for n in "123":
        same(q.plans("o"+n),q.plans("t"+n),"相同压力候选")
        original = {k:r["view"] for k,r in q.prior.plans("t"+n).items()}
        same(q.plans("h"+n),original,"相同迁移候选")
    for arm in "botrh":
        rows[arm] = [r for n in "123" for r in run(arm+n,count,receipts)]
        arms[arm] = old.measures(rows[arm])
        if arm in "rh":
            arms[arm]["flow"] = old.summarize([r for r in rows[arm] if r["group"]!="原文核实"])
    paired = {a+"-"+b:{k:old.compare(arms[b],arms[a],k) for k in ("hit","proven","success")}
              for a,b in ("ob","tb","to","hr")}
    prior = read("result", q.fixed.prior.FINAL)["arms"]
    for b in "bt":
        paired["h-prior-"+b] = {k:old.compare(prior[b],arms["h"],k) for k in ("hit","proven","success")}
    return dict(arms=arms,paired=paired,receipts=receipts),rows
