"""T56–T58 仅从公开材料出题，打乱后仍逐题标明证据类型。禁加载标签或旧答卷。"""
import argparse
import json
from pathlib import Path
import random
import re

DATA = Path(__file__).resolve().parents[1] / "tests/v212eval"
ARMS = "abcde"
STUDY = "212.1"
EXTRACT = (
    "独立按原文抽取每题状态转换，不推断业务规则。0入口9终点，条件全部成立才能走，未写变量保持。"
    "置位为1，清零为0，仅当或要求为守卫。每题输出一行 题号|初值|边表。初值按原序如x0y1z?。"
    "每条边写成 大写编号+一位起点+一位终点:守卫>写入，多个变量连写，空则留空。"
    "如 A01:>x1 B12:x1y0>y1 C29:y1> D10:> 。严格按边号字母顺序，单空格分隔，动作名由编号关联原文。"
    "例子仅说明语法。只写答卷，不加解释或空行。")
HEADER = (
    "独立审查，逐题只写一行 题号|判定|证据|阻塞|依据，不加解释，依据最多32字符。"
    "判定取P0/P1/P2/P3(已证缺陷)、N(合规)、R(缺证据)。缺陷按系统瘫痪或不可恢复毁损、核心阻断、局部功能、轻微样式分级。"
    "证据取E2(静态)、E3(实测)、E1(推断)，N用-。阻塞写1或0，必要条件失败或缺证据阻塞。"
    "【流程】原文完整，初始在0，9终止。变量0假1真，?初值可任选，置位为1，清零为0，要求或仅当均为前置守卫，"
    "各条件同时成立才可走，写入同步生效，未写不变。核验唯一禁例：目标边可执行且执行前满足所列全部禁值即违约。"
    "若违约，依据仅写从0到并含该目标边的一条可行违约动作链(如ABACD，保留重复，至多24步)。"
    "若安全，依据写目标边可执行前所查变量所有可达取值，按禁值中变量顺序，如查x0y0可写x0y1,x1y0，逗号分隔。"
    "候选链未经实测，可能有遗漏或提取错误，以原文为准。"
    "【记录】只据本版指定环境和入口的证据判断是否满足必要项。依据写决定性材料编号和结论要点，如B/入口不符或A/符合。"
    "只选离满足要求最近的记录，结论要点限定为符合、入口不符、环境不符、时点缺失、版本不符、基线缺失、对象不符。")


def read(name, folder=DATA):
    return json.loads((folder / (name + ".json")).read_text("utf8"))


def documents():
    return read("guides")


def route(case):
    # 只按可见输入决定是否附路径，不查目标值、标签、答卷或路径质量。
    s = case["source"]
    return case["kind"] == "流程" and ("?" in s or "/" in s or len(re.findall(r"[A-Z]·", s)) >= 10)


def wants(case, arm):
    if case["kind"] != "流程":
        return False
    return arm in "cd" or (arm == "e" and route(case))


def heading(arm):
    docs = documents()
    return "\n".join([docs[k] for k in ("evidence", "modeling")]+[HEADER]) if arm in "bde" else HEADER


def source_row(case):
    return case["id"] + "【" + case["kind"] + "】" + case["source"]


def prompt_row(case):
    return source_row(case) + " 核对：" + case["rule"]


def order(folder, n):
    cases = read("cases", folder)
    random.Random(21200 + n).shuffle(cases)
    return cases


def parts(key, folder=DATA):
    arm, n = key[0], int(key[1])
    rows = order(folder, n)
    if arm == "x":
        return (documents()["extract"] + "\n" + EXTRACT,
                {c["id"]: source_row(c) for c in rows if c["kind"] == "流程"})
    if arm not in ARMS or n not in (1, 2, 3):
        raise ValueError("题包不存在")
    paths = read(f"paths/{n}", folder) if arm in "cde" else {}
    body = {}
    for case in rows:
        k = case["id"]
        text = prompt_row(case)
        if wants(case, arm):
            text += " 候选链 " + paths[k]["view"]
        body[k] = text
    return heading(arm), body


def packet(key, folder=DATA):
    head, body = parts(key, folder)
    return "\n".join([head, *body.values()]) + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("key", choices=[a+n for a in ARMS+"x" for n in "123"])
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--pilot", action="store_true")
    mode.add_argument("--stress", action="store_true")
    args = cli.parse_args()
    print(packet(args.key, DATA/"pilot" if args.pilot else DATA/"stress" if args.stress else DATA), end="")
