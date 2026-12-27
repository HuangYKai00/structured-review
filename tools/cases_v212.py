"""独立有限状态穷举和语义见证校验。只在制题、评分、验证时读取设计稿，不调用被测搜索。"""
from collections import deque
from itertools import product
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet_v212 import DATA


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8", newline="\n") as fp:
        print(json.dumps(value, ensure_ascii=False, indent=2), file=fp)


def bits(text, unknown=False):
    if not re.fullmatch(r"(?:[a-z][01?])*" if unknown else r"(?:[a-z][01])*", text):
        raise ValueError("无效的变量赋值 " + text)
    out = dict(zip(text[::2], text[1::2]))
    if len(out)*2 != len(text):
        raise ValueError("变量重复")
    return out


def edges(raw):
    out = {}
    for token in raw.split():
        hit = re.fullmatch(r"([A-Z])(\d)(\d):([^>]*)>(.*)", token)
        if not hit or hit[1] in out:
            raise ValueError("编号或边错误 " + token)
        k, src, dst, pre, post = hit.groups()
        out[k] = (src, dst, bits(pre), bits(post))
    return out


def initial(start):
    parsed = bits(start, True)
    for values in product(*["01" if v == "?" else v for v in parsed.values()]):
        yield dict(zip(parsed, values))


def projection(state, keys):
    return "".join(x + state[x] for x in keys)


def follow(state, node, edge):
    src, dst, pre, post = edge
    if node == src and all(state[k] == v for k, v in pre.items()):
        return dst, state | post


def replay(label, path):
    # 接受任意真实反例，不要求与最短金标字符串相同。
    if not re.fullmatch("[A-Z]{1,24}", path) or path[-1] != label["target"]:
        return False
    graph, bad = edges(label["edges"]), bits(label["bad"])
    for state in initial(label["start"]):
        node = "0"
        for i, k in enumerate(path):
            after = k in graph and follow(state, node, graph[k])
            if not after:
                break
            if i == len(path)-1 and projection(state, bad) == label["bad"]:
                return True
            node, state = after
    return False


def solve(start, graph, target, bad):
    queue = deque(("0", values, "") for values in initial(start))
    seen, values, witness = set(), set(), ""
    while queue:
        src, state, path = queue.popleft()
        stamp = src, tuple(sorted(state.items()))
        if stamp in seen:
            continue
        seen.add(stamp)
        for k, edge in graph.items():
            after = follow(state, src, edge)
            if not after:
                continue
            if k == target:
                value = projection(state, bits(bad))
                values.add(value)
                if value == bad and not witness:
                    witness = path + k
            queue.append((*after, path+k))
    if not values:
        raise ValueError("本题目标不可达")
    return sorted(values), witness


def group(k):
    return next(name for cap, name in [(12,"状态组合"),(22,"异步顺序"),(32,"重试恢复"),
                (40,"跨模块"),(48,"守卫初值"),(60,"记录对照"),(66,"预试"),(82,"压力")] if int(k) <= cap)


def describe(edge, action, variant):
    src, dst, guard, writes = edge
    gate = "且".join(k+"="+v for k,v in guard.items())
    set_text = "、".join(k+("置位" if v=="1" else "清零") for k,v in writes.items())
    phrase = [f"{src}到{dst}", f"从{src}转{dst}", f"{src}→{dst}"][variant % 3]
    if gate:
        phrase += "要求" + gate
    if set_text:
        phrase += "，" + set_text
    return action + phrase


def flow(row):
    k, rule, breach, start, raw, expected, names = row
    target, bad = breach.split(":")
    acts = dict(zip(edges(raw), names.split(), strict=True))
    graph = edges(raw)
    if not bits(bad) or not set(bits(bad)) <= set(bits(start, True)):
        raise ValueError(k+" 禁例缺少变量")
    for src, dst, pre, post in graph.values():
        if src == "9" or not (pre.keys() | post.keys()) <= bits(start, True).keys():
            raise ValueError(k+" 非法声明")
    values, path = solve(start, graph, target, bad)
    if (expected == "D") != bool(path) or len(path)>24 or expected not in ("D","N"):
        raise ValueError(k+" 标签或链长错误")
    required = int(k) % 4 != 0
    scope = "必要项" if required else "非必要项"
    source = "初值"+start+"。" + "。".join(code+"·"+describe(edge,acts[code],int(k)+i)
                                               for i,(code,edge) in enumerate(graph.items()))+"。"
    case = dict(id=k,kind="流程",source=source,
                rule=f"{rule.rstrip('。')}。禁例{target}:{bad}。{scope}，按局部功能核查，主任务可继续且无数据毁损。")
    gold = dict(group=group(k),start=start,edges=raw,target=target,bad=bad,values=values,shortest=path,
                level="P2" if path else "N",grade="E2" if path else "-",block=int(required and bool(path)))
    if path and not replay(gold, path):
        raise ValueError(k+" 独立回放失败")
    return case, gold


def design(pilot=False):
    public, gold = [], {}
    files = ["pilot","precheck"] if pilot else ["state","async","module","control"]
    for name in files:
        for line in (DATA / "design" / (name+".txt")).read_text("utf8").splitlines():
            row = line.split("|")
            if len(row)==7:
                case, label = flow(row)
            else:
                k, demand, src, level, reason = row
                case = dict(id=k,kind="记录",rule=demand,source=src)
                label = dict(group=group(k),level=level,grade="E1" if level=="R" else "-",
                             block=int(level=="R"),reason=reason)
            public.append(case)
            gold[case["id"]] = label
    ids = range(61,67) if pilot else range(1,61)
    if [c["id"] for c in public] != [f"{i:02}" for i in ids]:
        raise ValueError("题号不完整")
    return public, gold


def freeze(pilot):
    folder = DATA/"pilot" if pilot else DATA
    if pilot:
        ref = DATA.parents[1]/"structured-review/references"
        guides = {key:(ref/(name+".md")).read_text("utf8").strip() for key,name in
                  [("evidence","evidence-policy"),("modeling","modeling"),("extract","extract")]}
        save(DATA/"guides.json", guides)
    cases, gold = design(pilot)
    save(folder/"cases.json", cases)
    save(folder/"labels/gold.json", gold)
    (folder/"outputs").mkdir(exist_ok=True)
    print(len(cases),"题，已证缺陷",sum(x["level"]=="P2" for x in gold.values()))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot",action="store_true")
    freeze(parser.parse_args().pilot)
