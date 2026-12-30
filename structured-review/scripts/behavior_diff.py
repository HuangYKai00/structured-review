"""用独立探针重放两版，分离行为变化和业务裁定。"""
from copy import deepcopy
from difflib import unified_diff
from probe_budget import allocate
from semantic_inputs import variants

from contract_checks import _value
from dimensions import dimensions
from snapshot import digest, require


def _neighbors(x, bounds):
    if type(x) is bool:
        yield not x
    elif type(x) is int:
        for n in [*bounds[:12], x, 0]:
            yield from (n-1, n, n+1)
    elif type(x) is float:
        yield from (-x, 0.0, x+0.5)
    elif isinstance(x, str):
        if x.replace(".", "", 1).isdigit():
            yield from ("1__2","0.0000000","9007199254740993")
        yield from ("", x+x, x[:-1], x[1:], x.swapcase(), " "+x, x+" ", x+"_", x+"é")
        yield x[:1]+"__"+x[1:]
    elif isinstance(x, list):
        yield from ([], x[:1], x[::-1], x[1:], x+x[:1])
    elif isinstance(x, dict):
        yield from _drop_keys(x)
    yield from _compatible(x)


def _compatible(x):
    # 旧接口的自动增量只做同类型变化。跨类型仅在显式建立的域内探索。
    for v in variants(x):
        if type(v) is type(x):
            yield v


def _drop_keys(x):
    for k in list(x)[:8]:
        yield {a:b for a,b in x.items() if a != k}


def _observe(fn, sample):
    try:
        value = deepcopy(fn(deepcopy(sample)))
        require(isinstance(value, dict) and type(value.get("ok")) is bool, "适配器须返回布尔 ok")
        return {"value":value, "key":_value(value)}
    except Exception as exc:
        return {"error":type(exc).__name__}


def _compare(old, new, sample):
    left, right = _observe(old,sample), _observe(new,sample)
    row = dict(input=sample, before=left.get("value"), after=right.get("value"))
    if "error" in left or "error" in right:
        return dict(row, kind="error", errors=[left.get("error"),right.get("error")])
    if left["key"] == right["key"]:
        return dict(row, kind="same")
    # 变化项反序复测，隔离次序依赖及非确定性。
    if _observe(new,sample) != right or _observe(old,sample) != left:
        return dict(row, kind="unstable")
    a,b = left["value"]["ok"],right["value"]["ok"]
    return dict(row, kind="changed" if a==b else ("opened" if b else "blocked"))


def _summary(rows, limited):
    changes = [i for i,r in enumerate(rows) if r["kind"] in ("opened","blocked","changed")]
    missing = [i for i,r in enumerate(rows) if r["kind"] in ("unstable","error")]
    runs = sum(r["kind"] != "skip" for r in rows)
    return dict(changes=changes, uncertain=missing, attempted=runs, truncated=limited,
                complete=bool(runs) and not limited and not missing)


def _check(old, new, valid, limit, before, after):
    require(callable(valid) and callable(old) and callable(new) and old is not new, "提供独立两版和域检查")
    require(type(limit) is int and 1 <= limit <= 512, "limit 为 1 至 512")
    require(before != after and before and after, "需两份不同源码")


def contrast(before, after, inputs, old, new, valid, *, fresh=(), limit=32):
    """只在获授权的调用者进程中使用。输入须为安全的普通 JSON，业务拒绝由适配器显式表示。"""
    _check(old,new,valid,limit,before,after)
    inputs, fresh = list(inputs), list(fresh)
    require(inputs and all(isinstance(x,dict) for x in inputs+fresh), "需要字典样本")
    require(len(_value([inputs,fresh])) <= 2000000, "样本过大")
    a,b = dimensions(before,inputs), dimensions(after,inputs)
    patch = list(unified_diff(before.splitlines(),after.splitlines(),n=0))
    changed = "\n".join(x[1:] for x in patch if x.startswith(("+","-")))
    seeds = sorted(set(b["boundaries"])-set(a["boundaries"])) + b["boundaries"]
    rows, limited, budget = allocate(inputs, fresh, seeds, limit, _neighbors,
                                     lambda c:_run(c,old,new,valid))
    body = dict(before=a["version"],after=b["version"],baseline=digest(inputs), seed_count=min(len(inputs),32),
                budget=budget, patch=dimensions(changed or " ")["families"],rows=rows,**_summary(rows,limited))
    return dict(**body,stamp=digest(body))


def _run(c, old, new, valid):
    allowed = valid(deepcopy(c))
    require(type(allowed) is bool, "需明确是否在授权输入域")
    if not allowed:
        return dict(input=c,kind="skip")
    return _compare(old,new,c)


def _validate_change(row):
    kind = row["kind"]
    require(kind in {"opened","blocked","changed","same","skip","unstable","error"}, "未知差分结果")
    if kind in {"skip","error","unstable"}:
        return
    left, right = row["before"], row["after"]
    a,b = left["ok"], right["ok"]
    require(type(a) is bool and type(b) is bool, "缺少业务决定")
    want = "same" if _value(left)==_value(right) else "changed"
    if a != b:
        want = "opened" if b else "blocked"
    require(kind == want, "变化分类和实际结果不符")


def _budget_check(budget, rows, used):
    require(used == budget["spent"] <= budget["limit"] <= 512, "预算不一致")
    require(len(rows) <= budget["scanned"] <= budget["ceiling"] <= 16384, "扫描越界")
    require(len(rows)-used == budget["skipped"], "跳过数不一致")
    for row in rows:
        require(isinstance(row["path"],list), "缺少路径")
        require(row["origin"] == ("auto" if row["path"] else "fresh"), "来源不符")


def diff_check(record):
    require(isinstance(record,dict), "需要差分对象")
    data = dict(record)
    require(data.pop("stamp",None)==digest(data), "记录指纹不符")
    require(data["before"] != data["after"], "比较版本相同")
    rows = data["rows"]
    require(len({_value(r["input"]) for r in rows})==len(rows), "重复输入")
    for row in rows:
        _validate_change(row)
    result = _summary(rows,data["truncated"])
    if "budget" in data:
        _budget_check(data["budget"], rows, result["attempted"])
    require(result.items() <= data.items(), "差分摘要不一致")
    return result
