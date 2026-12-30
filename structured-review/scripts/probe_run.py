"""授权探针的统一入口。命令行只读记录，不运行用户传入的代码。"""
from collections import Counter
from copy import deepcopy
from behavior_diff import contrast, diff_check
from counter_run import counter_check, exercise
from dimensions import dimensions, fingerprint
from snapshot import require
from semantic_inputs import domain, expand
from property_check import judge_delta, findings
from probe_guard import expression, siblings
from auto_semantics import triggered


def inspect_record(record):
    """对旧格式与新格式给出相同的列表和摘要，不改变原证据。"""
    if "spec" in record:
        check = counter_check({"before":record})
        pairs = record["rows"].items()
    else:
        check = diff_check(record)
        pairs = ((f"D{i:03}",row) for i,row in enumerate(record["rows"]))
    rows = [dict(deepcopy(r), id=k, outcome=r.get("status",r.get("kind"))) for k,r in pairs]
    counts = dict(Counter(r["outcome"] for r in rows))
    return dict(rows=rows, counts=counts, complete=check["complete"], stamp=record["stamp"])


def probe(source, spec, basis, expected, observe, *, build=None, axes=None, witnesses=None):
    """首审。实现和独立期望都接收字典。"""
    options = spec if "samples" in spec else {"balance":True, **spec}
    record = exercise(options,fingerprint(source),basis,expected,observe)
    inputs = [r["input"] for r in record["rows"].values()]
    coverage = _coverage(options)
    coverage['adapter'] = expression(inputs,build,axes,witnesses)
    coverage['semantics'] = triggered(options,source)
    if build is not None and not coverage['adapter']['complete']:
        coverage['needs_adapter'] = True
    return dict(record=record, dimensions=dimensions(source,inputs), coverage=coverage, **inspect_record(record))


def _coverage(spec):
    if "samples" not in spec:
        return {"mode":"axes"}
    count=len(spec["paths"])
    return dict(mode="expanded",automatic=count,skipped=spec["skipped"],
                truncated=spec["truncated"],needs_adapter=not count)


def _assessment(check,delta,expected):
    properties={**check["properties"],**judge_delta(delta["rows"],expected)}
    unknown=[k for k,v in properties.items() if "unknown" in v]
    auto=sum(x["origin"]=="auto" and x["kind"]!="skip" for x in delta["rows"])
    return dict(properties=properties,regressions=findings(properties),unknown=unknown,
                automatic=auto,needs_adapter=not auto)


def compare(before, after, record, expected, old, new, valid, *, fresh=(), limit=32, branches=None, build=None, axes=None, witnesses=None):
    """重放原组，另测新输入。old 和 new 由调用者加载到隔离初态。"""
    counter_check({"before":record})
    require(fingerprint(before)==record["version"], "原记录与源码不一致")
    require(before!=after and old is not new, "需独立两版")
    require(expected is not old, "期望不能复用旧实现")
    newer = exercise(record["spec"],fingerprint(after),record["basis"],expected,new)
    result = dict(record=newer, **inspect_record(newer))
    check = counter_check({"before":record,"after":result["record"]})
    samples = [r["input"] for r in result["rows"]]
    delta = contrast(before,after,samples,old,new,valid,fresh=fresh,limit=limit)
    extra = inspect_record(delta)
    verdict=_assessment(check,delta,expected)
    cross = siblings(newer,delta,verdict['properties'],branches)
    audit = expression(samples,build,axes,witnesses)
    ready = _ready(audit,cross,check,extra,verdict)
    return dict(**verdict, branches=cross, adapter=audit, ready=ready, record=result["record"], stamp=newer["stamp"], diff=delta, check=check,
                dimensions=dimensions(after,samples), rows=result["rows"]+extra["rows"],
                counts={**result["counts"],**extra["counts"]},
                complete=check["complete"] and extra["complete"] and not verdict["unknown"])


def _ready(audit,cross,check,extra,verdict):
    ready = audit['complete'] and cross['complete'] and check['clean'] and extra['complete']
    ready = ready and not verdict['unknown'] and not verdict['regressions']
    ready = ready and not any(v.get('remaining') for v in verdict['properties'].values())
    return ready
