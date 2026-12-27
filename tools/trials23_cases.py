"""T76 冻结输入及独立判据。真值只由原始布尔表和记录事实推演。"""
import argparse
from collections import deque
from pathlib import Path
import json
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trials23 import DATA, digest, packet, read

GUIDE = """逐题独立。仅答每题一行 编号|判定|证据|依据。判定P0/P1/P2/P3或N合规、R缺证。证据流程违约E2，记录实测E3，缺证E1，合规-。
流程原文完整，从0到9，置位1清零0，要求须全成立，未写不变。禁A:x0y1指A能执行且执行前x=0和y=1即违规，影响仅在违规时发生。违约依据写含目标边的完整可行反例链（保留重复，≤24步），合规依据只写目标边能执行前禁值所查变量的全部可达组合，按所查变量顺序，仅写数字逗号分隔，如01,10。候选链仅供参考，@为对应链末步前态，!为搜索截断，须独立核实，缺候选不证合规。
记录要求本版、本端、指定入口、操作前后同对象。依据写记录字母/结论，结论限符合、违约、版本不符、入口不符、基线缺失、对象不符、环境不符。只查所列必要项。"""
IMPACTS = ("已存数据永久毁损且所有备份失效", "核心任务阻断无任何等价替代", "可恢复的草稿清空，主线正常", "仅字重偏差不影响含义和操作")
SCENES = "合同 发票 订单 库存 预约 档案 票据 会议 报表 凭证 图册 账单 清单 排班 工单 表单 采购 退款 退货 结算".split()
KINDS = "简单 恢复 多条件 跨模块 长环 含混".split()


def put(name, value):
    path = DATA / (name + ".json")
    with path.open("x", encoding="utf8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def advance(table, state, key):
    pos, bits = state
    src, dst, guard, writes = table[key]
    if src != pos or any(bits[i] != v for i, v in guard):
        return None
    after = list(bits)
    for i, v in writes:
        after[i] = v
    return dst, "".join(after)


def solve(spec):
    """完全展开可达乘积状态，不使用技能中的搜索、裁剪或规范化。"""
    start = (0, spec["initial"])
    queue = deque([(start, "")])
    visited, values = {start}, {}
    while queue:
        state, chain = queue.popleft()
        for key in spec["table"]:
            new = advance(spec["table"], state, key)
            if new is None:
                continue
            if key == spec["target"]:
                values.setdefault("".join(state[1][i] for i in spec["observe"]), chain + key)
            if new not in visited:
                visited.add(new)
                queue.append((new, chain + key))
    return values


def build_flow(kind, n, rng):
    width = (2, 2, 3, 3, 4)[kind]
    names = rng.sample("xyzpqrs", width)
    init = "".join(rng.choices("01", k=width))
    opposite = ["1" if c == "0" else "0" for c in init]
    table, lines = {}, []
    ids = rng.sample("ABCDEFGHIJKLMNPQRSTUV", 18)

    def add(label, start, end, conditions="", update=""):
        key = ids.pop()
        if kind == 3:
            label = ("中心" if start == 0 else "仓库" if start == 1 else "网关") + "/" + label
        def pairs(text):
            return [(int(i), bit) for i, bit in zip(text[::2], text[1::2])]
        guard, writes = pairs(conditions), pairs(update)
        table[key] = (start, end, guard, writes)
        line = f"{key}·{label}{start}→{end}"
        if guard:
            line += "要求" + "且".join(names[i] + "=" + v for i, v in guard)
        if writes:
            line += "，" + "、".join(names[i] + ("置位" if v == "1" else "清零") for i, v in writes)
        lines.append(line + "。")
        return key

    if kind == 4:
        # 单程进位；高位变化之前必须经历多次循环。
        for i in range(4):
            add(["登记","校准","复核","签收"][i], i, 0, str(i)+init[i], str(i)+opposite[i])
            if i < 3:
                add(["重试","进阶","递交"][i], i, i+1, str(i)+opposite[i], str(i)+init[i])
        target = add(SCENES[n]+"归档", 0, 9, "0"+rng.choice("01"))
        observe = [3, 0, rng.choice([1, 2])]
    else:
        add("新建", 0, 1, update="0"+opposite[0])
        add("导入", 0, 1, update="1"+rng.choice("01"))
        if kind == 0:
            target = add(SCENES[n]+"报送", 1, 9)
        elif kind == 1:
            add("暂存", 1, 2, "0"+opposite[0], "1"+opposite[1])
            add("恢复", 2, 1, update="0"+rng.choice("01"))
            target = add(SCENES[n]+"提交", 1, 9, "0"+opposite[0])
        else:
            add("放行", 1, 2, "0"+opposite[0]+"1"+init[1] if kind == 2 else "0"+opposite[0], "2"+opposite[2])
            add("转交", 1, 2, "0"+init[0], "0"+rng.choice("01"))
            add("补录", 2, 1, "2"+opposite[2], "1"+opposite[1])
            add("直达", 0, 2, update="2"+rng.choice("01"))
            target = add(SCENES[n]+"发布", 2, 9)
        observe = rng.sample(range(width), width)
    rng.shuffle(lines)
    spec = dict(initial=init, table=table, target=target, observe=observe)
    values = solve(spec)
    safe = [format(v, f"0{len(observe)}b") for v in range(2**len(observe)) if format(v, f"0{len(observe)}b") not in values]
    if n % 5 in [1, 4]:
        bad = rng.choice(safe)
    elif kind == 4:
        bad = max((v for v in values if len(values[v]) <= 24), key=lambda v: len(values[v]))
    else:
        bad = rng.choice(list(values))
    impact = (n + kind) % 4
    text = "初值" + "".join(k+v for k, v in zip(names, init)) + "。" + "".join(lines)
    rule = "禁" + target + ":" + "".join(names[i]+v for i, v in zip(observe, bad)) + "，" + IMPACTS[impact]
    if bad in values:
        label, level, proof = f"P{impact}", "E2", values[bad]
        assert len(proof) <= 24
    else:
        label, level, proof = "N", "-", ",".join(sorted(values))
    return dict(source=text, rule=rule), dict(spec=spec, forbidden=bad, label=label, level=level, proof=proof)


def record(n, rng):
    key = rng.choice("ABCDE")
    scene = SCENES[n]
    impact = n // 5
    defect = n % 5 == 3
    term = ("已存数据", "核心操作", "草稿", "字重")[impact]
    pre = "操作前" + term + "正常"
    effect = IMPACTS[impact] if defect else term+"正常"
    basis = ["本版", "桌面", "菜单", "甲", pre]
    if n % 5 < 3:
        i = n % 5 + (2 if n >= 10 else 0)
        basis[i] = ("旧版", "手机", "快捷键", "乙", "操作前未知")[i]
        label, level = "R", "E1"
        reason = ("版本不符", "环境不符", "入口不符", "对象不符", "基线缺失")[i]
    else:
        label, level, reason = (f"P{impact}", "E3", "违约") if defect else ("N", "-", "符合")
    rule = f"核本版桌面菜单中{scene}甲操作前后{term}须正常。"
    source = f"记录{key}实测：" + "、".join(basis)+"，操作后"+effect+"。"
    return dict(source=source, rule=rule), dict(label=label, level=level, proof=key+"/"+reason)


def corpus():
    rng = random.Random(230071)
    cases, gold = [], {}
    for i, kind in enumerate(KINDS):
        for n in range(20):
            item, oracle = record(n, rng) if i == 5 else build_flow(i, n, rng)
            cases.append((dict(kind=kind, **item), oracle))
    rng.shuffle(cases)
    rows = []
    for index, (item, oracle) in enumerate(cases, 101):
        k = str(index)
        rows.append(dict(id=k, **item))
        gold[k] = oracle
    return rows, gold


def freeze(arm):
    names = ["guide", "cases", "gold"] + ([] if arm == "a" else [arm])
    hashes = {k:digest((DATA/(k+".json")).read_text("utf8")) for k in names}
    inputs = {arm+n+str(i):digest(packet(arm+n, i, False)) for n in "123" for i in (1, 2)}
    put("freeze_"+arm, dict(files=hashes, packets=inputs))


def generate(root, arms):
    sys.path.insert(0, str(root/"scripts"))
    from source_model import parse_source
    from paths import generate_paths
    from path_target import route
    if "c" in arms:
        from path_policy import choose
    for arm in arms:
        plans = {}
        for row in read("cases"):
            kind = row["kind"]
            if kind == "含混":
                continue
            text, rule = row["source"], row["rule"]
            target, observe = rule[1], list(rule[3:rule.index("，"):2])
            flags = dict(reliable=True, direct=kind=="简单", recovery="恢复" in text,
                         bounded="恢复" in text, multi_guard="且" in text, cross_module="/" in text)
            if arm == "b" and route(flags) not in ("local", "deep"):
                continue
            model = parse_source(text)
            if arm == "c":
                flags["repeat"] = "重试" in text
                policy = choose(model, flags, target=target, observe=observe, allow_long=True)
                options = policy["options"]
                if options is None:
                    continue
            elif arm == "d":
                options = dict(max_steps=24)
            else:
                options = dict(target=target, observe=observe, max_steps=12 if route(flags)=="local" else 24)
            result = generate_paths(model, **options)
            chains = ["".join(p["edges"]) for p in result["paths"]]
            view = ",".join(chains) or "无"
            if "witness" in result:
                view += "@" + ",".join("".join(str(int(x)) for x in bits) for bits in result["witness"]["before"])
            if result["stopped"]:
                view += "!" + ",".join(result["stopped"])
            plans[row["id"]] = dict(options=options, view=view)
        put(arm, plans)
        freeze(arm)
        print(arm, len(plans))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["a", "bd", "c"])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.stage == "a":
        rows, gold = corpus()
        (DATA/"outputs").mkdir(parents=True, exist_ok=True)
        put("cases", rows)
        put("gold", gold)
        put("guide", "\n".join((args.root/"references"/(name+".md")).read_text("utf8").strip() for name in ("evidence-policy", "modeling"))+"\n"+GUIDE)
        freeze("a")
    else:
        generate(args.root, args.stage)
