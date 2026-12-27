"""V2.3 原始迁移与压力题配对。s 为仅开发环境的可逆显示试验。"""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import packet_v22 as q
import eval_v22 as old
from fixed_v23 import DATA
from fixed_v213 import same

TERMS = {"要求":"?", "且":"&", "清零":"0", "置位":"1", "，":">", "、":"", "。":";"}


def notation(text):
    """限布尔位及单字母名。恢复原始标点和所有守卫、动作、写入后逐字核对。"""
    out = text
    for k,v in TERMS.items():
        out = out.replace(k,v)
    rows = []
    for part in out.split(";"):
        a,sep,writes = part.partition(">")
        row = a.replace("&","且").replace("?","要求")
        if sep:
            row += "，" + "、".join(k+("置位" if v=="1" else "清零") for k,v in re.findall("([a-z])([01])",writes))
        rows.append(row)
    same("。".join(rows), text, "压缩视图逐字还原")
    return out


def packet(key):
    source = "t"+key[1] if key[0]=="s" else key
    head,body = q.parts(source,q.plans(source))
    original,final = (q.source.read("resources",d) for d in (q.DATA,DATA))
    for name in ("references/evidence-policy.md","references/modeling.md"):
        head = head.replace(original[name].strip(),final[name].strip())
    if key[0]=="s":
        head += "\n可逆简写：分号分句，? 表示要求，& 表示且，> 后列同步写入，a0b1 表示 a 清零、b 置位。"
        for case in q.order(source):
            k,text = case["id"],case["source"]
            body[k] = body[k].replace(text,notation(text),1)
    return "\n".join([head,*body.values()])+"\n"


def scores(count):
    from eval_v212 import judge
    out = {}
    for arm in "hts":
        folder = q.corpus(arm)
        gold = q.source.read("labels/gold",folder)
        tests = []
        for i in "123":
            key = arm+i
            prompt = packet(key)
            reply = old.answer(key,DATA)
            replies = old.split_lines(reply,gold)
            same(set(replies),set(gold),"全题作答")
            results = {k:judge(gold[k],line) for k,line in replies.items()}
            tests.append(dict(key=key,inputs=count(prompt),outputs=count(reply),question=old.hashed(prompt),
                              answer=old.hashed(reply),rows=results))
        records = [r for test in tests for r in test["rows"].values()]
        names = "success fields reason grade_ok defect hit proven missed false_alarm".split()
        totals = {k:sum(int(r[k]) for r in records) for k in names}
        tokens = sum(t["inputs"]+t["outputs"] for t in tests)
        out[arm]=dict(tasks=len(records),tokens=tokens,per_case=tokens/len(records),
                      per_success=tokens/totals["success"],**totals,runs=tests)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("key",choices=[a+i for a in "hts" for i in "123"])
    print(packet(parser.parse_args().key),end="")
