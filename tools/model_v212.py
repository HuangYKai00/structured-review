"""把独立提取的转换还原为技能的 V2 JSON，实际生成验证路径。无标签依赖。"""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet_v212 import DATA, order, source_row
from cases_v212 import bits, edges, save

sys.path.insert(0, str(DATA.parents[1] / "structured-review/scripts"))
from model import normalize
from paths import generate_paths
from path_pack import pack_paths, unpack_paths


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def answer(key, folder=DATA):
    return (folder/"outputs"/(key+".txt")).read_text("utf8")


def split_lines(text, ids):
    rows = {}
    for line in text.splitlines():
        k = line.partition("|")[0]
        if k not in ids or k in rows:
            raise ValueError("题号不明或重复 "+k)
        rows[k] = line
    return rows


def flags(d):
    return {k:{"0":False,"1":True,"?":None}[v] for k,v in d.items()}


def convert(start, raw, source):
    # 动作名与模块前缀均由原文边号定位，不使用审查目标或标准答案。
    names = dict(re.findall(r"([A-Z])·([^。0-9]+?)(?=从?[0-9])",source))
    records, modules = [], {}
    for k, (src,dst,pre,post) in sorted(edges(raw).items()):
        name = names[k]
        mod = name.split("/")[0] if "/" in name else ""
        if mod:
            modules[mod] = None
        records.append({"id":k,"from":src,"to":dst,"action":name,"guard":flags(pre),"set":flags(post),
                        "evidence":k,"modules":[mod] if mod else [],"requirements":["R"]})
    nodes = {"0","9"} | {e[t] for e in records for t in ("from","to")}
    return normalize(dict(version=2,states=sorted(nodes),start="0",terminals=["9"],modules=modules,
                          requirements=["R"],initial=flags(bits(start,True)),edges=records))


def plan(model):
    result = generate_paths(model)
    packed = pack_paths(model,result)
    unpack_paths(model,packed)
    chains = ["".join(path) for path in packed["paths"]]
    view = ",".join(chains) or "无"
    for name in ["assumptions","partial_end","uncovered","stopped"]:
        if packed.get(name):
            view += " " + name + "=" + json.dumps(packed[name],ensure_ascii=False,separators=(",",":"))
    return dict(view=view,packed=packed,model_hash=digest(model))


def generate(n, folder=DATA):
    items = {c["id"]:c for c in order(folder,n) if c["kind"]=="流程"}
    rows = split_lines(answer("x"+str(n),folder),items)
    results = {}
    for k,c in items.items():
        try:
            _, start, raw = rows[k].split("|")
            m = convert(start,raw,c["source"])
        except (KeyError,TypeError,ValueError) as exc:
            results[k] = dict(error=str(exc),view="提取失败，核查原文")
        else:
            results[k] = plan(m)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("n",type=int,choices=[1,2,3])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--pilot",action="store_true")
    mode.add_argument("--stress",action="store_true")
    args = p.parse_args()
    root = DATA/"pilot" if args.pilot else DATA/"stress" if args.stress else DATA
    data = generate(args.n,root)
    save(root/f"paths/{args.n}.json",data)
    print(len(data),"输入，解析拒绝",sum("error" in v for v in data.values()))
