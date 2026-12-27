"""T47–T51 原答卷复算。四种条件只切换指南和路径，不调用外部服务。"""
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import packet_v21 as prompts
from model_v21 import extraction
from replay_v21 import load, answer, encoder

ARMS = "abcd"
FIELDS = ("category", "level", "grade", "block", "source", "environment", "chain")
COSTS = ("review_input", "extraction_input", "extraction_output", "tool_output", "answer", "retry")
RANK = {"-":0, "E1":1, "E2":2, "E3":3}


def digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def reply(key, pilot):
    if pilot or key == "x1":
        return answer(key)
    return (prompts.DATA / "final/outputs" / (key+".txt")).read_text("utf8")


def receipts(pilot=False):
    """出题与答卷均按统一换行摘要。复核确认以后才能建立新基线。"""
    keys = ["x1"] + [a+n for a in ARMS for n in "123"]
    files = {key: dict(packet=digest(prompts.packet(key, pilot, archived=True)), answer=digest(reply(key, pilot))) for key in keys}
    gold = load("labels/gold" if pilot else "final/labels/gold")
    return dict(files=files, gold=digest(json.dumps(gold, ensure_ascii=False, sort_keys=True)))


def parse(text, pilot=False):
    result = {}
    for line in text.splitlines():
        cells = line.split("|")
        if len(cells) != 9 or cells[0] in result or not cells[-1].strip() or len(cells[-1]) > 40:
            raise ValueError("题号重复、列数或说明长度无效 " + line)
        k, category, level, grade, block, source, env, path, _ = cells
        if category not in ("D","N","R") or block not in ("0","1") or grade not in RANK:
            raise ValueError("无效的类别、阻塞或证据 " + k)
        result[k] = [category, level, grade, int(block), source, env, path]
    if set(result) != {c["id"] for c in prompts.cases(pilot)}:
        raise ValueError("缺题或编号异常")
    return result


def score(gold, row):
    diff = [k for k, a, b in zip(FIELDS, gold[:7], row, strict=True) if a != b]
    return dict(errors=diff, correct=not diff, missed=gold[0] == "D" and row[0] != "D",
                false_alarm=gold[0] != "D" and row[0] == "D", upgrade=RANK[row[2]] > RANK[gold[2]],
                unsupported_e3=row[2] == "E3" and (gold[2] != "E3" or row[4:6] != gold[4:6]))


def distribution(values):
    ordered = sorted(values)
    return dict(median=median(values), p95=ordered[ceil(len(values)*0.95)-1], total=sum(values))


def summarize(rows):
    good = sum(r["correct"] for r in rows)
    stats = {key:distribution([r["cost"][key] for r in rows]) for key in (*COSTS, "total")}
    chains = [r for r in rows if r["id"] in {"01","03","04","05"}]
    return dict(tasks=len(rows), correct=good,
                errors={key:sum(key in r["errors"] for r in rows) for key in FIELDS},
                **{k:sum(r[k] for r in rows) for k in ("missed","false_alarm","upgrade","unsupported_e3")},
                chains=sum("chain" not in r["errors"] for r in chains),
                cost=stats, per_success=round(stats["total"]["total"]/good, 2) if good else None)


def distribute(total, ids):
    # 多题共用前言。把分词边界余量一并按固定题号均分，确保总数与真实题包一致。
    share, remainder = divmod(total, len(ids))
    return {k:share+int(n < remainder) for n,k in enumerate(sorted(ids))}


def charge_extraction(count):
    tables = extraction()
    sources = {c["id"]:count(prompts.row(c, "x1")+"\n") for c in prompts.CASES[:6]}
    replies = {k:count("@"+k+"\n"+s) for k,s in tables.items()}
    input_share = distribute(count(prompts.packet("x1"))-sum(sources.values()), sources)
    output_share = distribute(count(answer("x1"))-sum(replies.values()), replies)
    return {k:(sources[k]+input_share[k], replies[k]+output_share[k]) for k in tables}


def task_costs(key, count, pilot=False):
    # 单次抽取冻结后复用。比较每种方案时，按完整处理一批所需的原文提取各计一次。
    uses_paths = key[0] in "cd"
    extract = charge_extraction(count) if uses_paths else {}
    raw = reply(key, pilot)
    replies = {line[:2]:count(line+"\n") for line in raw.splitlines()}
    cases = prompts.cases(pilot)
    inputs = {c["id"]:count(prompts.row(c, key)+"\n") for c in cases}
    common = distribute(count(prompts.packet(key, pilot, archived=True))-sum(inputs.values()), inputs)
    extra = distribute(count(raw)-sum(replies.values()), replies)
    result = {}
    for case in cases:
        k = case["id"]
        ex, table = extract.get(k, (0,0))
        plain = count(prompts.row(case, "a1")+"\n")
        tool = inputs[k]-plain
        cost = dict(review_input=plain+common[k], extraction_input=ex, extraction_output=table,
                    tool_output=tool, answer=replies[k]+extra[k], retry=0)
        # 工具结果（含提示）已在题包内，表也已在提取答复内。不重复计入命令封装及 stdin。
        result[k] = dict(cost,total=sum(cost.values()))
    return result


def evaluate(count, pilot=False):
    prefix = "" if pilot else "final/"
    if receipts(pilot) != load(prefix+"labels/receipts"):
        raise ValueError("题包、答卷或预设标注发生变化，请重新复核")
    gold = load(prefix+"labels/gold")
    outputs = {}
    for arm in ARMS:
        tasks, drift = [], {}
        runs = {}
        for n in "123":
            key = arm+n
            rows = parse(reply(key, pilot), pilot)
            costs = task_costs(key, count, pilot)
            runs[key] = rows
            for k, values in sorted(rows.items()):
                tasks.append(dict(id=k, run=key, cost=costs[k], **score(gold[k], values)))
        for i, name in enumerate(FIELDS):
            drift[name] = [k for k in gold if len({r[k][i] for r in runs.values()}) != 1]
        outputs[arm] = dict(summary=summarize(tasks), drift=drift, rows=tasks)
    return outputs


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    encode = encoder()
    print(json.dumps(evaluate(lambda s:len(encode(s)), args.pilot), ensure_ascii=False, indent=2))
