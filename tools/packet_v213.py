"""新题只读取公开材料、独立提取和技能输出，不引用标准答案。"""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_v213 as study
from study_v213 import DATA, order, goal, signals
from packet_v212 import HEADER, documents, prompt_row, read
from model_v212 import answer, convert, split_lines
from model import parse_model
from paths import generate_paths
from path_target import route
from path_brief import brief_paths, restore_brief


def extractions(key):
    if key[0] == "b":
        return {}
    role = ("x" if key[0] == "d" else "l") + key[1]
    return split_lines(answer(role, DATA), {c["id"] for c in order(key[1])})


def model_for(case, rows):
    if "守卫|" in case["source"]:
        return parse_model(case["source"])
    _, start, raw = rows[case["id"]].split("|")
    return convert(start, raw, case["source"])


def request(case, arm):
    if arm == "b" or case["kind"] != "流程":
        return None
    if arm == "d":
        return {}
    mode = route(signals(case))
    if mode not in ("deep", "local"):
        return None
    target, observe = goal(case)
    return dict(target=target, observe=observe, max_steps=24 if mode=="deep" else 12)


def view(plan):
    # 只显示题面可回查的单字母编号，避免按词拼接有歧义的多字符编号。
    if any(not isinstance(item, str) for item in plan["paths"]):
        raise ValueError("请保留原编号数组")
    rows = ",".join(plan["paths"]) or "无"
    if "witness" in plan:
        w = plan["witness"]
        rows += " 前态" + "".join(w["observe"]) + "=" + ",".join(
            "".join("?" if v is None else str(int(v)) for v in values) for values in w["before"])
        if w["omitted"]:
            rows += " 省略" + str(w["omitted"])
    for name in ["assumptions","partial_end","uncovered","stopped","failures","uncovered_requirements","limits"]:
        if plan.get(name):
            rows += " " + name + "=" + json.dumps(plan[name],ensure_ascii=False,separators=(",",":"))
    return rows


def plans(key):
    rows = extractions(key)
    out = {}
    for case in order(key[1]):
        options = request(case, key[0])
        if options is None:
            continue
        try:
            model = model_for(case, rows)
        except (KeyError, ValueError, TypeError) as e:
            out[case["id"]] = dict(view="提取失败，回原文", error=str(e))
            continue
        result = generate_paths(model, **options)
        payload = brief_paths(model, result)
        if result != restore_brief(model, payload):
            raise ValueError("还原失败")
        out[case["id"]] = dict(view=view(payload), payload=payload)
    return out


def parts(key, candidates=None, folder=DATA/"final"):
    guide = documents()["modeling"] if key[0] == "d" else read("resources", folder)["references/modeling.md"].strip()
    note = "表中从0开始，9结束，初值、守卫和写入用布尔量，-为空。候选的前态按链顺序列所查变量在末步执行前的值。"
    head = "\n".join([documents()["evidence"], guide, HEADER, note])
    body = {}
    for case in order(key[1]):
        k = case["id"]
        suffix = (" 候选链 " + candidates[k]["view"]) if candidates and k in candidates else ""
        body[k] = prompt_row(case) + suffix
    return head, body


def packet(key, folder=DATA/"final"):
    head, body = parts(key, plans(key), folder)
    return "\n".join([head, *body.values()]) + "\n"


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", choices=[a+n for a in "bdt" for n in "123"])
    print(packet(parser.parse_args().key),end="")
