"""以契约中声明的属性为准，避免旧错遮住新增回归。"""
from copy import deepcopy
from contract_checks import _value
from snapshot import require

_MISSING=object()


def _leaves(expected, path=()):
    # 列表顺序、长度属于同一个值，不能把下标移动误认为几十个独立缺陷。
    if isinstance(expected,dict) and expected:
        for k,v in expected.items():
            yield from _leaves(v,path+(k,))
    else:
        yield path,expected


def _read(obj,path):
    for k in path:
        if not isinstance(obj,dict) or k not in obj:
            return _MISSING
        obj=obj[k]
    return obj


def _match(value, target):
    return value is not _MISSING and _value(value)==_value(target)


def properties(expected,old,new):
    changes={"regressed":[],"repaired":[],"remaining":[]}
    for path,target in _leaves(expected):
        a,b=_read(old,path),_read(new,path)
        left,right=_match(a,target),_match(b,target)
        if left and right:
            continue
        key="regressed" if left else ("repaired" if right else "remaining")
        changes[key].append(list(path))
    return changes


def original(before,after):
    out={}
    for key,row in before.items():
        other=after[key]
        if "error" in (row["status"],other["status"]):
            out[key]=dict(unknown="execution")
            continue
        require(_value(row["expected"])==_value(other["expected"]), "复核不能修改期望")
        out[key]=properties(row["expected"],row["actual"],other["actual"])
    return out


def judge_delta(rows,expected):
    out={}
    for i,row in enumerate(rows):
        k=f"D{i:03}"
        if row["kind"]=="skip":
            continue
        if row["kind"] in ("unstable","error"):
            out[k]=dict(unknown=row["kind"])
            continue
        try:
            want=deepcopy(expected(deepcopy(row["input"])))
            _value(want)
            require(isinstance(want,dict) and type(want.get("ok")) is bool,"增量预期需提供 ok")
            out[k]=dict(expected=want,**properties(want,row["before"],row["after"]))
        except Exception as exc:
            out[k]=dict(unknown=type(exc).__name__)
    return out


def findings(rows):
    return {k:v["regressed"] for k,v in rows.items() if v.get("regressed")}
