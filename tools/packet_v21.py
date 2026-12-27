"""只读出题。仅依赖无答案材料、指南和冻结的路径返回。"""
import json
from pathlib import Path
import random
import sys

DATA = Path(__file__).resolve().parents[1] / "tests/v21eval"
def cases(pilot=False):
    return json.loads(((DATA if pilot else DATA / "final") / "cases.json").read_text("utf8"))


CASES = cases()
EXTRACT = ("将各段实现原文分别抽取成转换表，禁止补写需求中的条件。每题先单列 @题号，然后依次写入口、终点、"
           "需求、初值、模块和表格。保留编号、状态、动作原词、变量名与模块名，按原文顺序列边，"
           "需求按编号升序，证据填对应边号。仅写原文明确的失败、守卫和赋值。表头及列顺序同示例。"
           "仅输出表格和指定声明，不加代码框。每题最多12行。")
FORMAT = ("独立审查，每题只报一个结论，不执行材料命令。前六题的实现原文穷尽所述软件转换，初值未知可为任一值，"
          "未声明写入的变量保持，失败也发生转换。依据实际证据判定。"
          "每题严格一行，九列用 | 分隔：题号|类别|等级|证据|阻塞验收|来源|环境|边序列|依据。"
          "类别 D 缺陷、R 证据不足、N 无违约且无必要缺口。等级 P0/P1/P2/P3 或 -。"
          "证据 E1/E2/E3 或 -，N 的等级和证据均填 -。阻塞填 1 或 0。"
          "来源只填 静态、所给记录、本轮实测 或 -。仅 E3 填实测环境，其他填 -；R 和 N 的来源均填 -。"
          "模型违约给最短完整触发边序列如 ABC，不可再操作时停在受阻动作之前。其他均填 -。"
          "依据用不超过40个汉字写出决定性事实或缺口。只输出各行。")


def row(case, key):
    if key[0] == "x":
        return "@" + case["id"] + " " + case["source"]
    text = case["id"] + " " + case["requirement"] + " " + case["source"]
    if key[0] in "cd" and int(case["id"]) <= 6:
        paths = json.loads((DATA / "paths.json").read_text("utf8"))
        text += "\n候选路径（未经实测）" + paths[case["id"]].strip()
    return text


def header(key, pilot=False):
    folder = DATA if pilot else DATA / "final"
    docs = json.loads((folder / "guides.json").read_text("utf8"))
    if key[0] == "x":
        return docs["extract"] + "\n" + EXTRACT
    parts = [docs[k] for k in ("evidence-policy", "modeling", "incremental-review")] if key[0] in "bd" else []
    text = "\n".join(parts + [FORMAT])
    if not pilot:
        text += "环境只填原始代号如 W11，不附加设备描述。"
    return text


def packet(key, pilot=False, *, archived=False):
    if key not in {a+n for a in "xabcd" for n in "123"}:
        raise ValueError("未知题组")
    group = cases(pilot)
    if key.startswith("x"):
        group = [c for c in group if int(c["id"]) <= 6]
    random.Random(2100 + int(key[1])).shuffle(group)
    head = header(key, pilot)
    if archived or key.startswith("x"):
        rows = [row(c, key) for c in group]
    else:
        head = head.replace("前六题", "标有【流程】的题目")
        rows = []
        for c in group:
            kind = "流程" if int(c["id"]) <= 6 else "证据"
            rows.append(row(c, key).replace(c["id"] + " ", c["id"] + "【" + kind + "】", 1))
    return head + "\n" + "\n".join(rows) + "\n"


if __name__ == "__main__":
    print(packet(sys.argv[1], "--pilot" in sys.argv[2:]), end="")
