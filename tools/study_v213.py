"""V2.1.3 新题与提取题包。独立枚举真值，不根据生成路径挑题。"""
from pathlib import Path
import random
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixed_v213 import DATA
from cases_v212 import bits, edges, solve, flow, save
from packet_v212 import EXTRACT, read, documents, source_row
from stress_v212 import create

# 六个独立短场景。local 中的通知/导出旁路不返回被查流程。
SIMPLE = [
    ("归档B前必须复核x=1", "B:x0", "x0", "A01:> B19:>", "D", "录入 归档"),
    ("发布B前必须授权x=1", "B:x0", "x0", "A01:>x1 B19:x1>", "N", "授权 发布"),
    ("补领E前仍需有效凭证x=1", "E:x0", "x0", "A01:>x1 B12:>x0 C21:> D29:> E19:> F03:> G39:>", "D",
     "领证 失效 重试 取消 补领 旁路预览 旁路结束"),
    ("补传D前须复核x=1", "D:x0", "x0", "A01:>x1 B12:>x0 C21:>x1 D19:> E29:> F03:> G34:> H49:>", "N",
     "复核 过期 恢复 补传 放弃 旁路导出 旁路下载 旁路结束"),
    ("投递F前不可已撤销y=1", "F:y1", "y0", "A01:> B12:>y1 C23:> D31:> E39:> F19:> G04:> H49:>", "D",
     "排队 撤销 故障 重试 丢弃 投递 旁路查询 旁路退出"),
    ("兑付E前不得冻结y=1", "E:y1", "y0", "A01:> B12:>y1 C21:>y0 D29:> E19:> F04:> G43:> H39:>", "N",
     "受理 冻结 恢复 作废 兑付 旁路通知 旁路回执 旁路结束")
]


def table(start, raw, names):
    def fmt(d):
        return ",".join(k + "=" + ("true" if v == "1" else "false") for k, v in d.items()) or "-"
    lines = ["入口：0", "终点：9", "需求：R", "初值：" + fmt(bits(start)),
             "|编号|起点|动作|到达|需求|守卫|写入|证据|"]
    for (k, (src, dst, pre, post)), name in zip(edges(raw).items(), names.split(), strict=True):
        lines.append("|".join([k, src, name, dst, "R", fmt(pre), fmt(post), k]))
    return "\n".join(lines)


def build():
    rng = random.Random(2132719)
    tasks, labels = [], {}
    goals = [(0, 0)] * 4 + [(8, 12)] * 5 + [(13, 16)] * 3
    rng.shuffle(goals)
    for i, goal in enumerate(goals, 1):
        row = create(rng, f"{i:02}", goal)
        case, g = flow(row)
        case["source"] = "\n" + table(row[3], row[4], row[6])
        tasks.append(case)
        labels[case["id"]] = dict(g, group="已有转换表")
    for i, fields in enumerate(SIMPLE, 13):
        case, g = flow([str(i), *fields])
        tasks.append(case)
        labels[case["id"]] = dict(g, group="局部恢复" if "旁路" in case["source"] else "直接判断")
    for k, text, rule, reason in (
        ("19", "A 旧版详情页已导出。B 本版设置页仅有预览。", "本版详情页须导出。", "A/版本不符"),
        ("20", "A 本版平板完成扫码。B 桌面端仅有登录记录。", "本版手机须完成扫码。", "A/环境不符"),
    ):
        tasks.append(dict(id=k, kind="记录", source=text, rule=rule))
        labels[k] = dict(group="原文核实", level="R", grade="E1", block=1, reason=reason)
    return tasks, labels


def order(n):
    tasks = read("cases", DATA)
    random.Random(21300 + int(n)).shuffle(tasks)
    return tasks


def signals(case):
    s = case["source"]
    if case["kind"] != "流程":
        return {"reliable": False}
    if "守卫|" in s:
        return {"reliable": True, "multi_guard": True}
    if "重试" in s or "恢复" in s:
        return {"reliable": True, "recovery": True, "bounded": "旁路" in s}
    return {"direct": True}


def goal(case):
    target, flags = re.search("禁例([A-Z]):([a-z01]+)", case["rule"]).groups()
    return target, list(bits(flags))


def extract(key):
    from path_target import route
    arm, n = key
    old = arm == "x"
    guide = documents()["extract"] if old else read("resources", DATA)["references/extract.md"].strip()
    note = "按完整流程提取。" if old else "仅提取通向所查动作及其失败恢复出口的局部流程。已说明不返回的独立旁路可省，保留原编号。"
    head = [guide, EXTRACT, note]
    for case in order(n):
        if case["kind"] != "流程" or "守卫|" in case["source"]:
            continue
        if not old and route(signals(case)) == "direct":
            continue
        head.append(source_row(case) + ("" if old else " 查动作" + goal(case)[0] + "。"))
    return "\n".join(head) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 1:
        cases, gold = build()
        save(DATA / "cases.json", cases)
        save(DATA / "labels/gold.json", gold)
        (DATA / "outputs").mkdir(exist_ok=True)
        print(len(cases), "题", [len(v.get("shortest", "")) for v in gold.values()])
    else:
        print(extract(sys.argv[1]), end="")
