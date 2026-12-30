"""检查探针能否表达声明的输入变化及复核同因分支。"""
from collections import defaultdict
from copy import deepcopy
from contract_checks import _value
from snapshot import require


def _project(samples, build):
    entries, errors = [], {}
    for i, sample in enumerate(samples):
        key = f"C{i:03}"
        try:
            value = build(deepcopy(sample))
            entries.append((key, sample, _value(value), value))
        except Exception as exc:
            errors[key] = type(exc).__name__
    return entries, errors


def _axis(entries, field):
    groups, values = {}, set()
    if any(field not in s for _,s,_,_ in entries):
        return "missing"
    for key, sample, observed, _ in entries:
        value = _value(sample[field])
        values.add(value)
        rest = _value({k:v for k,v in sample.items() if k != field})
        first = groups.setdefault(rest, (key, value, observed))
        if first[1] != value and first[2] != observed:
            return [first[0],key]
    if len(values) < 2:
        return "fixed"
    return "absorbed" if len(groups) < len(entries) else "confounded"


def _witness(entries, predicate):
    for key, _, _, value in entries:
        try:
            found = predicate(deepcopy(value))
            require(type(found) is bool, "见证必须是布尔值")
        except Exception as exc:
            return "error:" + type(exc).__name__
        if found:
            return key
    return "missing"


def expression(samples, build=None, axes=None, witnesses=None):
    """build 使用同一构造器的可序列化实参快照，不调用被测函数。"""
    if build is None:
        return dict(complete=False, gaps=["build"])
    entries, errors = _project(samples, build)
    return _expression_summary(samples,entries,errors,axes,witnesses)


def _expression_summary(samples,entries,errors,axes,witnesses):
    fields = list(axes) if axes is not None else sorted({k for s in samples for k in s})
    pairs = {field:_axis(entries,field) for field in fields}
    seen = {k:_witness(entries,fn) for k,fn in (witnesses or {}).items()}
    return _gaps(fields,pairs,seen,errors)


def _gaps(fields,pairs,seen,errors):
    gaps = [k for k,v in pairs.items() if isinstance(v,str)]
    gaps += [k for k,v in seen.items() if not v.startswith("C")]
    return dict(pairs=pairs, witnesses=seen, errors=errors, gaps=gaps,
                complete=bool(fields or seen) and not (errors or gaps))


def _cases(record, delta):
    for k,v in record["rows"].items():
        yield k, v["input"], v.get("expected")
    for i,row in enumerate(delta["rows"]):
        if row["kind"] != "skip":
            yield f"D{i:03}", row["input"], None


def _verdict(item, fields, expected):
    if "unknown" in item or not isinstance(expected,dict):
        return "unknown"
    if not all(f in expected for f in fields):
        return "unknown"
    for state in ("regressed","remaining","repaired"):
        if any(p and p[0] in fields for p in item[state]):
            return state
    return "kept"


def _branch(cases, properties, select, required, fields):
    require(len(set(required)) >= 2 and fields and not isinstance(fields,str),
            "请提供至少两条不同分支及预期属性列表")
    require(all(isinstance(x,str) and x for x in required), "分支名称须为非空字符串")
    return _classify(cases,properties,select,required,fields)


def _classify(cases,properties,select,required,fields):
    groups = {name:defaultdict(list) for name in required}
    errors = []
    for key, sample, expected in cases:
        item = properties[key]
        try:
            name = select(deepcopy(sample))
            if name is None:
                continue
            require(isinstance(name,str) and name, "无效分支")
            status = _verdict(item, fields, item.get("expected",expected))
            groups.setdefault(name,defaultdict(list))[status].append(key)
        except Exception:
            errors.append(key)
    return _summary(groups,errors)


def _summary(groups,errors):
    missing = [k for k,v in groups.items() if not v]
    blocked = [k for k,v in groups.items() if set(v) & {"regressed","remaining","unknown"}]
    return dict(groups={k:dict(v) for k,v in groups.items()}, errors=errors,
                missing=missing, blocked=blocked, complete=not (errors or missing or blocked))


def siblings(record, delta, properties, branches):
    cases = list(_cases(record,delta))
    checks = {k:_branch(cases,properties,*v) for k,v in (branches or {}).items()}
    return dict(roots=checks, complete=bool(checks) and all(v["complete"] for v in checks.values()))
