"""T88/T96 机器路径对照。每版独立进程加载，输出逐题事实，不将候选视为审查结论。"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("full", "drop_last", "target", "none")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


# 下面四组原始设计中 0/1 表示保持初始值或取其反值，均以“交付”执行前为核验点。
# 各含汇合、重试、恢复、跨服务守卫。故意包含未到终点的目标及目标同步写入。
FLOWS = (
    """录入 01 - 01
导入 02 - 11
恢复 21 11 01
签字 13 01 21
撤销 31 21 2000
重试 12 01 1100
重建 11 00 0131
回滚 32 11 1031
交付 34 21 0010
存档 49 - -""",
    """重试 00 00 01
排队 01 01 00
冲正 10 10 11
预约 12 11 10
确认 20 20 21
复核 23 21 20
交接 34 30 31
重置 40 31 -
交付 09 01 00""",
    """门户/录入 01 - 01
门户/导入 02 - 21
服务/复用 12 01 11
服务/暂存 23 10 31
服务/锁定 23 11 21
门户/退回 31 31 0111
仓库/同步 32 21 1000
门户/恢复 21 21 01
网关/交付 39 01 0030""",
    """初始化 01 - 01
委托 01 - 11
补录 12 0110 1131
核定 12 0011 21
恢复 21 21 0031
重试 21 31 0110
登记 23 11 31
缓存 32 31 1021
结算 13 0131 01
交付 34 1131 1020
回执 49 - -"""
)


def build(layout, index, rng, solve):
    names = rng.sample("abcdefghijklmnpqrstuvwxy", 4)
    initial = "".join(rng.choices("01", k=4))
    labels = rng.sample("ABCDEFGHIJKLMNOPQRSTUVWXYZ", 20)
    table, statements = {}, []

    def bits(text):
        return [(int(i), str(int(v) ^ int(initial[int(i)]))) for i, v in zip(text[::2], text[1::2])]

    def add(label, start, end, guards, writes):
        key = labels.pop()
        table[key] = start, end, guards, writes
        transition = rng.choice((f"{start}到{end}", f"{start}→{end}", f"从{start}转{end}"))
        row = f"{key}·{label}{transition}"
        if guards:
            row += "要求" + "且".join(names[i] + "=" + value for i, value in guards)
        if writes:
            row += "，" + "、".join(names[i] + ("置位" if v == "1" else "清零") for i, v in writes)
        statements.append(row + "。")
        return key

    # 在不同位置加入一段或两段中转，源表独立生成受控原文。
    rows = layout.splitlines()
    pivot = rng.choice([i for i, r in enumerate(rows) if "交付" not in r])
    for number, row in enumerate(rows):
        label, edge, guard, write = row.split()
        start, end = map(int, edge)
        if number == pivot:
            for station in range(5, 6 + index % 2):
                add("中转", start, station, [], [])
                start = station
        key = add(label, start, end, bits(guard), bits(write))
        if label.endswith("交付"):
            target = key
    rng.shuffle(statements)
    text = "初值" + "".join(n + b for n, b in zip(names, initial)) + "。" + "".join(statements)
    order = rng.sample(range(4), 4)
    spec = dict(initial=initial, table=table, target=target, observe=order)
    values = solve(spec)
    # 在生成题组时用独立全状态枚举选取困难正例和相邻不可达组合，之后冻结。
    if index % 3 != 1:
        legal = [v for v in values if len(values[v]) <= 24]
        bad = max(legal, key=lambda v: len(values[v]))
    else:
        guards = table[target][2]
        choices = [f"{n:04b}" for n in range(16) if f"{n:04b}" not in values]
        same_guard = [v for v in choices if all(v[order.index(i)] == b for i, b in guards)]
        bad = rng.choice(same_guard or choices)
    parts = [f"{names[i]}={b}" for i, b in zip(order, bad)]
    rule = "交付前不得同时满足" + rng.choice(("、", "且", "与")).join(parts) + "。"
    return dict(source=text, rule=rule), dict(spec=spec, forbidden=bad)


def holdout(solve):
    rng = random.Random(240088)
    raw = [build(layout, n, rng, solve) for layout in FLOWS for n in range(12)]
    rng.shuffle(raw)
    questions, gold = [], {}
    for i, (case, truth) in enumerate(raw, 1):
        key = f"H{i:02d}"
        questions.append(dict(id=key, **case))
        gold[key] = truth
    return questions, gold


def legacy(folder):
    def read(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    for name, expected in read("freeze_c")["files"].items():
        content = (folder / (name + ".json")).read_text("utf8")
        require(hashlib.sha256(content.encode()).hexdigest() == expected, f"冻结资料变化 {name}")
    selected, gold = read("c"), read("gold")
    rows = [{k: c[k] for k in ("id", "source", "rule")} for c in read("cases") if c["id"] in selected]
    require(len(rows) == 80, "旧样本数异常")
    return rows, {r["id"]: gold[r["id"]] for r in rows}


def public_inputs(source, rule):
    """评测端的受控语法适配器。输入只有公开题面，可靠信号由完整解析保证。"""
    if rule.startswith("禁"):
        target = rule[1]
        observe = re.findall(r"([a-z])[01]", rule.split("，")[0])
    else:
        target, = re.findall(r"([A-Z])·(?:[一-鿿]+/)?交付(?=从|[0-8])", source)
        observe = re.findall(r"([a-z])=[01]", rule)
    flags = dict(reliable=True, repeat="重试" in source, recovery="恢复" in source,
                 bounded="恢复" in source, multi_guard="且" in source, cross_module="/" in source)
    require(observe and len(set(observe)) == len(observe), "公开要求无法定位观察变量")
    return target, observe, flags

def produce(source, rule, arm, count):
    import review
    from path_brief import brief_paths
    from path_target import route
    from source_model import parse_source

    model = parse_source(source)
    target, observe, flags = public_inputs(source, rule)
    mode = route(flags, adaptive=True)
    require(mode in ("local", "deep"), "预期应触发的流程被跳过")
    args = SimpleNamespace(target=None if arm == "none" else target,
                           observe={"full": observe, "drop_last": observe[:-1]}.get(arm, []),
                           limits={"max_steps": 12 if mode == "local" else 24})
    plan = review._auto(model, flags, args)
    short = brief_paths(model, plan)
    tokens = count(json.dumps(short, ensure_ascii=False, separators=(",", ":")) + "\n")
    return plan, tokens, mode


def inspect(plan, ref, advance, solve, source):
    """逐步按原始表验证候选的每一次转换和写前值。只拿完全独立的枚举作分母。"""
    spec, bad = ref["spec"], ref["forbidden"]
    table = spec["table"]
    names = source.split("。")[0][2::2]
    observed, lengths = set(), []
    witness = plan.get("witness")
    if witness:
        require(witness["target"] == spec["target"] and len(witness["before"]) == len(plan["paths"]),
                "见证目标或前态数异常")
    for n, path in enumerate(plan["paths"]):
        state = (0, spec["initial"])
        edges = path["edges"]
        require(0 < len(edges) <= plan["limits"]["max_steps"], "空路径或超出步数上限")
        for i, edge in enumerate(edges):
            before = state[1]
            state = advance(table, state, edge)
            require(state is not None, "原表无法回放候选")
            if edge == spec["target"]:
                bits = "".join(before[j] for j in spec["observe"])
                observed.add(bits)
                if bits == bad:
                    lengths.append(i + 1)
        if witness:
            shown = [before[names.index(k)] == "1" for k in witness["observe"]]
            require(edges[-1] == spec["target"] and shown == witness["before"][n], "见证前态不匹配")
    values = solve(spec)
    require(observed <= values.keys(), "出现不可达状态")
    return dict(defect=bad in values, found=bad in observed, complete=observed == values.keys(),
                shortest=bool(lengths) and min(lengths) == len(values[bad]), paths=len(plan["paths"]),
                stopped=bool(plan["stopped"]))


def evaluate(rows, gold, count, advance, solve):
    results = {"digest": digest([rows, gold])}
    for arm in ARMS:
        totals, detail = Counter(), {}
        for row in rows:
            key = row["id"]
            plan, tokens, mode = produce(row["source"], row["rule"], arm, count)
            facts = inspect(plan, gold[key], advance, solve, row["source"])
            totals.update(**facts, tokens=tokens, cases=1)
            detail[key] = dict(**facts, tokens=tokens, mode=mode, reasons=plan["stopped"])
        omitted = [k for k, r in detail.items() if r["defect"] and not r["found"]]
        results[arm] = dict(totals, missed=len(omitted), omitted=omitted,
                            per_case=totals["tokens"]/len(rows), rows=detail)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--cases", action="store_true", help="仅输出保留题，不含答案")
    args = parser.parse_args()
    root = args.root.resolve()
    package = args.package.resolve() if args.package else root / "structured-review"
    require((package / "scripts/review.py").is_file(), "未找到受测包")
    sys.path[:0] = [str(package / "scripts"), str(root / "tools")]
    from trials23_cases import advance, solve
    new = holdout(solve)
    if args.cases:
        print(json.dumps(new[0], ensure_ascii=False))
        return
    import os
    import tiktoken
    import review
    require(Path(review.__file__).resolve() == (package / "scripts/review.py").resolve(), "载入包错配")
    cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
    if cache.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
    encode = tiktoken.get_encoding("cl100k_base").encode_ordinary
    report = dict(unit="cl100k_base, --brief JSON + LF", scope="候选程序可见性，非 AI 答卷或业务漏检")
    for key, data in [("legacy", legacy(root / "tests/v23eval/trial")), ("holdout", new)]:
        report[key] = evaluate(*data, lambda s: len(encode(s)), advance, solve)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
