"""从有依据的种子合成近邻，按真实行为差异排序。只处理内存 JSON。"""
from copy import deepcopy
from itertools import combinations, product, zip_longest

from contract_checks import _value
from convergence import _shape
from necessity import _concrete
from snapshot import digest, require


def _text(value, tokens):
    for token in tokens:
        # 同一片段在独立词、长词内部及两个词的接缝处可能具有不同含义。
        yield "独立", token
        yield "左接", token + value
        yield "右接", value + token
        for suffix in tokens:
            if token != suffix:
                yield "词间接缝", token + suffix
        yield "重复片段", token + token
        yield "删除片段", value.replace(token, "", 1)
        for i in range(1, len(token)):
            left, right = token[:i], token[i:]
            if left in value:
                yield "跨右界", value.replace(left, token, 1)
            if right in value:
                yield "跨左界", value.replace(right, token, 1)


def _sequence(value):
    yield "逆序", value[::-1]
    yield "清空", []
    for i, item in enumerate(value):
        yield "缺项", value[:i] + value[i+1:]
        yield "重入", value[:i+1] + [item] + value[i+1:]
        if i:
            yield "移首", [item] + value[:i] + value[i+1:]


def _edits(seed, axis):
    field = axis["field"]
    for value in axis["values"]:
        yield "替代", value
    original = seed[field]
    if type(original) is bool:
        yield "反转", not original
    elif type(original) is int:
        for x in [original, *axis["values"]]:
            if type(x) is int:
                yield "下界邻点", x-1
                yield "上界邻点", x+1
    elif isinstance(original, list):
        yield from _sequence(original)
    elif isinstance(original, str):
        yield from _text(original, axis.get("tokens", []))
    if axis.get("omit"):
        yield "省略", _ABSENT


_ABSENT = object()


def _tokens(seed, name, tokens):
    require(isinstance(tokens, list) and len(tokens) <= 12, "最多 12 个词段")
    require(not tokens or isinstance(seed[name], str), "仅文字字段能提供词段")
    require(all(_concrete(t) and len(t) <= 32 for t in tokens), "词段应为 1 至 32 字")


def _axis(seed, axis):
    require(isinstance(axis, dict) and {"field","values"} <= axis.keys() <=
            {"field","values","tokens","omit"}, "轴需要 field 和 values")
    name, values = axis["field"], axis["values"]
    require(_concrete(name) and name in seed, "字段须来自种子")
    require(isinstance(values, list) and len(values) <= 32, "每轴最多 32 个替代值")
    _tokens(seed, name, axis.get("tokens", []))
    require(type(axis.get("omit", False)) is bool, "omit 须为布尔值")
    require(not isinstance(seed[name], list) or len(seed[name]) <= 64, "序列最多 64 项")
    return name


def _choices(seed, name, axis):
    seen = {_value(seed[name])}
    changes = []
    for kind, value in _edits(seed, axis):
        key = None if value is _ABSENT else _value(value)
        if key not in seen:
            changes.append((name, kind, value))
            seen.add(key)
    require(changes, "轴没有产生变化，请增加替代值")
    return changes


def _streams(axes):
    # 轮转抽取每个单轴及轴对的第一例，再扩展后续候选。
    streams = [product(a) for a in axes]
    streams.extend(product(a,b) for a,b in combinations(axes, 2))
    yield ()
    for wave in zip_longest(*streams):
        yield from (edits for edits in wave if edits)


def _round_robin(streams):
    return (x for wave in zip_longest(*streams) for x in wave if x)


def _balanced(axes):
    # 小预算先让每个字段独立翻转，再交替补单轴和成对输入。
    ordered = sorted(axes, key=len)
    yield ()
    for a in ordered:
        yield (a[0],)
    singles = _round_robin([a[1:] for a in ordered])
    pairs = [product(a,b) for a,b in combinations(ordered,2)]
    joint = _round_robin(pairs)
    for pair, one in zip_longest(joint, singles):
        if pair:
            yield pair
        if one:
            yield (one,)


def _make(seed, edits):
    sample = dict(seed)
    changes = {}
    for name, kind, value in edits:
        changes[name] = kind
        if value is _ABSENT:
            sample.pop(name)
        else:
            sample[name] = value
    return dict(input=deepcopy(sample), changes=changes)


def _policy(spec):
    _shape(spec, "seed axes limit balance" if "balance" in spec else "seed axes limit")
    require(type(spec.get("balance",False)) is bool, "balance 须为布尔值")
    return _balanced if spec.get("balance") else _streams


def _generate(spec):
    policy = _policy(spec)
    seed, axes, limit = spec["seed"], spec["axes"], spec["limit"]
    require(isinstance(seed, dict) and isinstance(axes, list) and 1 <= len(axes) <= 8, "提供对象种子和 1 至 8 轴")
    require(type(limit) is int and 2 <= limit <= 512, "limit 应为 2 至 512")
    require(len(_value(spec)) <= 32768, "种子或变换过大")
    names = [_axis(seed, a) for a in axes]
    require(len(set(names)) == len(names), "同字段合并到同一轴")
    choices = [_choices(seed, k, a) for k,a in zip(names, axes)]
    total = 1 + sum(map(len, choices)) + sum(len(a)*len(b) for a,b in combinations(choices,2))
    cases, size = {}, 0
    for i, edits in enumerate(policy(choices)):
        if i >= limit:
            break
        case = _make(seed, edits)
        size += len(_value(case))
        require(size <= 2000000, "候选过大，请缩小种子或 limit")
        cases[f"C{i:03}"] = case
    return dict(cases=cases, omitted=total-len(cases), plan=digest([spec,cases]), executed=False)


def _grade(row, seen):
    _shape(row, "basis expected before after evidence reached")
    require(_concrete(row["basis"]) and _concrete(row["evidence"]), "需业务依据与实测定位")
    key = "".join(row["evidence"].split()).casefold()
    require(key not in seen, "重复实测定位")
    seen.add(key)
    require(type(row["reached"]) is bool, "缺少触达标记")
    if not row["reached"]:
        return "未触达"
    expected, before, after = (_value(row[k]) for k in ("expected","before","after"))
    if expected == after:
        return "保持" if before == after else "修复"
    if before == expected:
        return "疑似回归"
    return "原有失败" if before == after else "仍失败且行为改变"


def _compare(out, run):
    _shape(run, "plan old new observations")
    require(run["plan"] == out["plan"], "须用原计划")
    old, new = run["old"], run["new"]
    require(_concrete(old) and _concrete(new) and old.strip() != new.strip(), "版本缺失或相同")
    rows = run["observations"]
    cases, seen = out["cases"], set()
    require(isinstance(rows, dict) and rows.keys() <= cases.keys(), "计划外观察")
    result = {k:_grade(rows[k], seen) if k in rows else "未测" for k in cases}
    risks = ["疑似回归","仍失败且行为改变","原有失败","未触达","未测"]
    selected = [k for k in result if result[k] in risks]
    selected.sort(key=lambda k:(risks.index(result[k]), len(cases[k]["changes"]), len(_value(cases[k]["input"]))))
    out.update(results=result, investigate=selected)


def counterexamples(data):
    require(isinstance(data, dict), "需要反例生成请求")
    out = _generate({k:v for k,v in data.items() if k != "run"})
    if "run" in data:
        _compare(out, data["run"])
    return out
