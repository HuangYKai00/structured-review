"""T56–T58 离线计分。语义、字段、错漏、提取和成本使用各自的分母。"""
from collections import Counter
from hashlib import sha256
import json
from math import ceil, comb
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import packet_v212 as p
import cases_v212 as ref
import model_v212 as models
from replay_v21 import encoder


def check(ok, message):
    if not ok:
        raise ValueError(message)


def visible(label, plan):
    if not label["shortest"]:
        return None
    # 反例可以是更长路径中的前缀。不能只看是否覆盖目标边。
    return any(ref.replay(label, "".join(chain[:i+1]))
               for chain in plan.get("packed",{}).get("paths",[])
               for i, code in enumerate(chain) if code == label["target"])


def extraction(folder, cases, labels, n):
    stored = p.read("paths/"+str(n),folder)
    check(stored == models.generate(n,folder), "路径存档变化")
    result = {}
    for case in cases:
        if case["kind"] != "流程":
            continue
        k = case["id"]
        label, path = labels[k], stored[k]
        trusted = models.plan(models.convert(label["start"],label["edges"],case["source"]))
        result[k] = dict(parsed="error" not in path, exact=trusted["model_hash"]==path.get("model_hash"),
                         paths_equal=trusted==path, visible=visible(label,path),
                         reference_visible=visible(label,trusted), stopped=path.get("packed",{}).get("stopped",[]))
    return result


def semantic(label, level, proof):
    if not proof or len(proof)>32 or label["level"]!=level and not level.startswith("P"):
        return False
    if "reason" in label:
        return level==label["level"] and proof==label["reason"]
    if level.startswith("P"):
        return ref.replay(label,proof)
    if level=="N" and label["level"]=="N":
        return sorted(proof.split(","))==label["values"]
    return False


def judge(label, line):
    cells = line.split("|")
    level,grade,block,proof = cells[1:] if len(cells)==5 else ("invalid","?","?","")
    defect = label["level"].startswith("P")
    flagged = level in ("P0","P1","P2","P3")
    fields = [level,grade,block]==[label["level"],label["grade"],str(label["block"])]
    reason = semantic(label,level,proof)
    return dict(group=label["group"],truth=label["level"],level=level,grade=grade,defect=defect,flagged=flagged,
                fields=fields,reason=reason,success=fields and reason,grade_ok=grade==label["grade"],
                unsupported_e3=grade=="E3" and label["grade"]!="E3",
                hit=flagged and defect,proven=flagged and defect and reason,
                missed=defect and not flagged,false_alarm=flagged and not defect)


def allocate(rows, total, count):
    # 前言及分词边界误差均摊；逐题加总必须与整批实际文本一致。
    lengths = {k:count(text+"\n") for k,text in rows.items()}
    share, rem = divmod(total-sum(lengths.values()),len(rows))
    return {k:lengths[k]+share+int(i<rem) for i,k in enumerate(sorted(rows))}


def extraction_cost(folder, n, selected, count):
    if not selected:
        return {},{}
    head, src = p.parts("x"+n,folder)
    src = {k:text for k,text in src.items() if k in selected}
    raw = models.answer("x"+n,folder)
    replies = models.split_lines(raw,{c["id"] for c in p.read("cases",folder) if c["kind"]=="流程"})
    replies = {k:line for k,line in replies.items() if k in selected}
    prompt = "\n".join([head,*src.values()])+"\n"
    subset = raw if len(selected)==len(p.parts("x"+n,folder)[1]) else "\n".join(replies.values())+"\n"
    outputs = {k:replies.get(k,"") for k in selected}
    return allocate(src,count(prompt),count),allocate(outputs,count(subset),count)


def costs(key, folder, cases, replies, count):
    arm,n = key
    chosen = {c["id"] for c in cases if p.wants(c,arm)}
    ext_in,ext_out = extraction_cost(folder,n,chosen,count)
    original = ("b" if arm in "bde" else "a") + n
    _,base = p.parts(original,folder)
    _,rows = p.parts(key,folder)
    inputs = allocate(base,count(p.packet(original,folder)),count)
    body = {k:replies.get(k,"") for k in rows}
    out = allocate(body,count(models.answer(key,folder)),count)
    tools = {k:count(rows[k]+"\n")-count(base[k]+"\n") for k in rows}
    if chosen:
        tools[min(chosen)] += count(p.packet(key,folder))-sum(inputs.values())-sum(tools.values())
    check(sum(inputs.values())+sum(tools.values())==count(p.packet(key,folder)), "题包成本不守恒")
    result = {}
    for k in rows:
        cost = dict(review=inputs[k], extract_in=ext_in.get(k,0), extract_out=ext_out.get(k,0),
                    tool=tools[k],answer=out[k],retry=0)
        cost["cold"] = sum(cost.values())
        cost["warm"] = cost["cold"]-cost["extract_in"]-cost["extract_out"]
        result[k]=cost
    return result


def classify(row, info):
    if row["success"]:
        return "通过"
    if not info or not row["modeled"]:
        return "无候选的判定或依据错误"
    if not info["exact"]:
        return "提取不一致伴随错误"
    if row["defect"] and not info["visible"] and not row["proven"]:
        return "未给出反例且未能举证"
    return "已给候选后判定或依据错误"


def trial(key,folder,labels,extracted,count):
    cases = p.order(folder,int(key[1]))
    replies = models.split_lines(models.answer(key,folder),labels)
    charges = costs(key,folder,cases,replies,count)
    rows = []
    for case in cases:
        k = case["id"]
        row = judge(labels[k],replies.get(k,""))
        row.update(id=k,run=key,modeled=p.wants(case,key[0]),cost=charges[k],route=p.route(case))
        row["stage"] = classify(row,extracted.get(k))
        rows.append(row)
    return rows


def ratio(a,b):
    return round(a/b,6) if b else None


def dist(values,success):
    ordered = sorted(values)
    return dict(total=sum(ordered),median=median(ordered),p95=ordered[ceil(.95*len(ordered))-1],
                per_success=ratio(sum(ordered),success))


def summarize(rows):
    fields = ("defect","flagged","hit","proven","missed","false_alarm","success","fields",
              "reason","grade_ok","modeled","unsupported_e3")
    d = {field:sum(r[field] for r in rows) for field in fields}
    d.update(tasks=len(rows),miss_rate=ratio(d["missed"],d["defect"]),
             false_rate=ratio(d["false_alarm"],len(rows)-d["defect"]),
             false_share=ratio(d["false_alarm"],d["flagged"]),
             clean=sum(r["truth"]=="N" for r in rows),
             clean_false=sum(r["truth"]=="N" and r["flagged"] for r in rows),
             levels_ok=sum(r["truth"]==r["level"] and r["defect"] for r in rows),
             stage=dict(Counter(r["stage"] for r in rows)))
    d["totals"]={key:sum(r["cost"][key] for r in rows) for key in rows[0]["cost"]}
    for kind in ("cold","warm"):
        d[kind]=dist([r["cost"][kind] for r in rows],d["success"])
    return d


def measures(rows):
    by_id = {}
    for r in rows:
        by_id.setdefault(r["id"],[]).append(r)
    drift=[k for k,v in by_id.items() if len({r["grade"] for r in v})!=1]
    result = dict(summary=summarize(rows),drift=sorted(drift),
                  defect_drift=sorted(k for k in drift if by_id[k][0]["defect"]))
    for key in ("run","group","route"):
        result[key]={str(a):summarize([r for r in rows if r[key]==a]) for a in sorted({r[key] for r in rows})}
    result["flow"]=summarize([r for r in rows if r["group"]!="记录对照"])
    result["cases"]={k:{field:sum(r[field] for r in v) for field in
                      ("hit","proven","success","false_alarm")} for k,v in sorted(by_id.items())}
    return result


def compare(reference, candidate, field):
    a,b = reference["cases"],candidate["cases"]
    check(a.keys()==b.keys(),"配对题号不符")
    gains = sorted(k for k in a if a[k][field]<2<=b[k][field])
    losses = sorted(k for k in a if b[k][field]<2<=a[k][field])
    n = len(gains)+len(losses)
    d = min(len(gains),len(losses))
    # 配对不一致题使用双侧精确二项检验。同题三轮只投一票。
    exact = min(1,2*sum(comb(n,i) for i in range(d+1))/2**n)
    result = dict(gains=gains,losses=losses,paired_p=round(exact,6))
    for kind in ("cold","warm"):
        delta = candidate["summary"][kind]["total"]-reference["summary"][kind]["total"]
        net = len(gains)-len(losses)
        result[kind] = dict(delta_per_round=delta/3,per_gross_gain=ratio(delta,3*len(gains)),
                            per_net_gain=ratio(delta,3*net) if net>0 else None)
    return result


def receipts(folder,keys):
    return {k:dict(input=sha256(p.packet(k,folder).encode()).hexdigest(),
                   output=sha256(models.answer(k,folder).encode()).hexdigest()) for k in keys}


def evaluate(count, pilot=False, stress=False):
    check(not (pilot and stress),"预试和压力组分开")
    folder = p.DATA/"pilot" if pilot else p.DATA/"stress" if stress else p.DATA
    rounds = "1" if pilot else "123"
    arms = "bd" if pilot or stress else p.ARMS
    cases,labels = p.read("cases",folder),p.read("labels/gold",folder)
    if stress:
        from stress_v212 import build
        expected = build()
    else:
        expected = ref.design(pilot)
    check((cases,labels)==expected,"设计稿、题面或标签变动")
    if not pilot:
        for name,code in p.read("preregistered").items():
            check(sha256((p.DATA/name).read_bytes()).hexdigest()==code,"预置资料变动 "+name)
    graphs = {n:extraction(folder,cases,labels,int(n)) for n in rounds}
    keys = [a+n for a in arms+"x" for n in rounds]
    rows = {a:[row for n in rounds for row in trial(a+n,folder,labels,graphs[n],count)] for a in arms}
    stats = {a:measures(rr) for a,rr in rows.items()}
    paired = {} if pilot else {a+"-b":{field:compare(stats["b"],stats[a],field)
                                     for field in ("hit","proven","success")} for a in arms if a not in "ab"}
    return dict(receipts=receipts(folder,keys),extraction=graphs,arms=stats,paired=paired),rows


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--pilot",action="store_true")
    mode.add_argument("--stress",action="store_true")
    args = cli.parse_args()
    enc = encoder()
    results,rows = evaluate(lambda s:len(enc(s)),args.pilot,args.stress)
    folder = p.DATA/"pilot" if args.pilot else p.DATA/"stress" if args.stress else p.DATA
    for stem,body in (("result",results),("rows",rows)):
        check(p.read(stem,folder)==body,stem+" 与冻结结果不符")
    print(json.dumps({k:v["summary"] for k,v in results["arms"].items()}, ensure_ascii=False,indent=2))
