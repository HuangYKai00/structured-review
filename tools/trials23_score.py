"""T76 逐题核验。程序回放与独立答卷分列。无答卷不计分。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trials23 import DATA, digest, packet, read
from trials23_cases import advance, corpus, put, solve


def canonical(value):
    return json.loads(json.dumps(value))


def check_arm(arm):
    for name, expected in read("freeze_" + arm)["files"].items():
        if digest((DATA/(name+".json")).read_text("utf8")) != expected:
            raise ValueError("冻结数据变化 " + name)
    for n in "123":
        for batch in (1, 2):
            packet(arm+n, batch)


def replay(spec, chain):
    if not chain or len(chain) > 24 or chain[-1] != spec["target"]:
        return None
    state = 0, spec["initial"]
    for key in chain:
        if key not in spec["table"]:
            return None
        before = state[1]
        state = advance(spec["table"], state, key)
        if state is None:
            return None
    return "".join(before[i] for i in spec["observe"])


def proof(ref, label, evidence):
    if "spec" not in ref:
        return label == ref["label"] and evidence == ref["proof"]
    if label == "N" and ref["label"] == "N":
        return sorted(evidence.split(",")) == ref["proof"].split(",")
    return label in ("P0", "P1", "P2", "P3") and replay(ref["spec"], evidence) == ref["forbidden"]


def judge(ref, cells):
    label, level, evidence = cells[1:] if len(cells) == 4 else ("invalid", "?", "")
    defect, flagged = ref["label"].startswith("P"), label in ("P0","P1","P2","P3")
    fields = (label, level) == (ref["label"], ref["level"])
    valid = proof(ref, label, evidence)
    return dict(truth=ref["label"], level=label, grade=level, defect=defect, flagged=flagged,
                fields=fields, reason=valid, success=fields and valid, grade_ok=level==ref["level"],
                unsupported_e3=level=="E3" and ref["level"]!="E3",
                hit=defect and flagged, proven=defect and flagged and valid,
                missed=defect and not flagged, false_alarm=flagged and not defect)


def machine(arm):
    """按原始表逐步回放候选，不把目标边覆盖率当作找到了反例。"""
    gold = read("gold")
    plans = {} if arm == "a" else read(arm)
    results = Counter(total=0, defects=0, modeled=len(plans), counterexamples=0,
                      modeled_defects=0, all_values=0, stopped=0)
    omitted = []
    for k, ref in gold.items():
        if "spec" not in ref:
            continue
        spec, bad = ref["spec"], ref["forbidden"]
        values = solve(spec)
        results["total"] += 1
        results["defects"] += int(bad in values)
        if k not in plans:
            continue
        results["modeled_defects"] += int(bad in values)
        view, _, stopped = plans[k]["view"].partition("!")
        results["stopped"] += bool(stopped)
        text, _, shown = view.partition("@")
        observed = [replay(spec, c) for c in text.split(",")]
        if shown and shown.split(",") != observed:
            raise ValueError(k+" 候选前态不实")
        results["all_values"] += set(observed)-{None} == set(values)
        results["counterexamples"] += bad in observed
        if bad in values and bad not in observed:
            omitted.append(k)
    return dict(results, omitted=omitted)


def split_answers(raw, ids):
    rows = {}
    for line in raw.splitlines():
        k = line.partition("|")[0]
        if k in rows or k not in ids:
            raise ValueError("重复或陌生题号 "+k)
        rows[k] = line
    if rows.keys() != set(ids):
        raise ValueError("缺题 "+",".join(sorted(set(ids)-rows.keys())))
    return rows


def run(key, count, receipts):
    from eval_v212 import allocate
    gold, cases = read("gold"), read("cases")
    raw = (DATA/"outputs"/(key+".txt")).read_text("utf8")
    replies = split_answers(raw, gold)
    inputs = [packet(key, i) for i in (1, 2)]
    refs = [packet("a"+key[1], i) for i in (1, 2)]
    costs = [sum(count(t) for t in texts) for texts in (inputs, refs)]
    receipts[key] = dict(inputs=[digest(t) for t in inputs], output=digest(raw))
    answers = allocate(replies, count(raw), count)
    base = allocate({c["id"]:c["id"]+" "+c["source"]+c["rule"] for c in cases}, costs[1], count)
    plans = {} if key[0]=="a" else read(key[0])
    extra = allocate({k:" 候选"+v["view"] for k,v in plans.items()}, costs[0]-costs[1], count) if plans else {}
    rows = []
    for case in cases:
        k = case["id"]
        verdict = judge(gold[k], replies[k].split("|"))
        cost = dict(review=base[k], tool=extra.get(k,0), answer=answers[k])
        cost["cold"] = cost["warm"] = sum(cost.values())
        stage = "通过" if verdict["success"] else "依据" if verdict["fields"] else "判定"
        rows.append(dict(verdict, run=key, id=k, group=case["kind"], modeled=k in plans,
                         stage=stage, cost=cost, route=k in plans))
    if sum(r["cost"]["cold"] for r in rows) != costs[0] + count(raw):
        raise ValueError("题包与答卷计量不守恒")
    return rows


def evaluation(arms, count):
    from eval_v212 import measures, summarize, compare
    if canonical(corpus()) != [read("cases"), read("gold")]:
        raise ValueError("原始设计与题面或真值不符")
    receipts, stats = {}, {}
    for arm in arms:
        check_arm(arm)
        rows = [r for n in "123" for r in run(arm+n, count, receipts)]
        metrics = measures(rows)
        metrics["flow"] = summarize([r for r in rows if r["group"]!="含混"])
        metrics["machine"] = machine(arm)
        metrics["majority"] = {f:sum(v[f]>=2 for v in metrics["cases"].values())
                               for f in ("success", "hit", "proven", "false_alarm")}
        metrics["errors"] = {r["run"]+"/"+r["id"]:r["stage"] for r in rows if not r["success"]}
        stats[arm] = metrics
    pairs = {a+"-"+b:{f:compare(stats[b], stats[a], f) for f in ("success","hit","proven","false_alarm")}
             for a,b in ("ba","ca","cb","da","dc") if a in arms and b in arms}
    return dict(receipts=receipts, arms=stats, paired=pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arms", default="abcd", type=lambda text:"".join(dict.fromkeys(text)))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--machine", action="store_true")
    modes.add_argument("--save", action="store_true")
    modes.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not args.arms or set(args.arms)-set("abcd"):
        parser.error("组名应为 abcd 的子集")
    if args.machine:
        for arm in args.arms:
            check_arm(arm)
            print(arm, machine(arm))
    else:
        from replay_v21 import encoder
        enc = encoder()
        result = evaluation(args.arms, lambda text:len(enc(text)))
        if (args.save or args.verify) and args.arms!="abcd":
            parser.error("仅完整四组可保存或复核")
        if args.save:
            put("result", result)
        if args.verify and result != read("result"):
            raise ValueError("与已存分数不符")
        for arm, values in result["arms"].items():
            print(arm, values["summary"], values["majority"])
        print(json.dumps({k:v["success"] for k,v in result["paired"].items()}, ensure_ascii=False))
