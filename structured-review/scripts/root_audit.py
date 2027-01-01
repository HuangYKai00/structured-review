"""单独核对原反例和稳定业务规则。保留原判定，禁止样例改名绕过停修。"""
from convergence import converge, _evaluate, _shape, _names, _fact, _case
from snapshot import require


def _bindings(roots, cases):
    require(isinstance(roots,dict) and roots, "缺根因与检查项对应表")
    groups, index, evidence = {}, {}, set()
    for root, link in roots.items():
        _shape(link,"contract members")
        require(_fact(link["contract"]) and link["contract"].strip() not in evidence, "缺依据或同一根因重复登记")
        evidence.add(link["contract"].strip())
        ids = _names(link["members"])
        require(ids and ids <= cases and not ids.intersection(index), "未知、空或重复归属的检查项")
        groups[root] = link["contract"]
        index.update({key:_case(root) for key in ids})
    require(index.keys()==cases, "检查清单仍有未归属项")
    return groups,index


def _panels(row, panels, known):
    require(isinstance(panels,list) and len(panels)>=2,"需要两遍独立发现记录")
    ids, reports, seen = set(),set(),set()
    for part in panels:
        _shape(part,"version reviewer evidence found")
        require(part["version"]==row["version"], "审查对象漂移")
        for key,bucket in (("reviewer",ids),("evidence",reports)):
            require(_fact(part[key]) and part[key].strip() not in bucket, "缺少不同审查者或独立证据")
            bucket.add(part[key].strip())
        seen.update(_names(part["found"]))
    require(seen <= known, "审查发现未归入清单")
    return tuple(sorted(reports)), seen


def _aggregate(members, results):
    values = [results.get(k,["pending","未覆盖 "+k]) for k in members]
    for status in ("fail","pending","pass"):
        facts = [v[1] for v in values if v[0]==status]
        if facts:
            return [status, facts[0]]


def _fold(row, roots, index, panels, received):
    proof, seen = _panels(row,panels,set(index))
    require(proof not in received, "不可复用独立审查记录")
    received.add(proof)
    results = row["results"]
    failed = {k for k,v in results.items() if v[0]=="fail"}
    require(seen<=failed, "仅录入已证实发现，须有对应失败证据")
    merged = {}
    for key,link in roots.items():
        status = _aggregate(link["members"], results)
        merged[key] = status
    tried = sorted({index.get(k,k) for k in row["attempted"]})
    return dict(row,results=merged,attempted=tried),seen


def _rows(data, roots, index):
    samples = data["experiment"]["rounds"]
    passes = data["panels"]
    require(isinstance(passes,list) and len(passes)==len(samples), "每轮须附独立发现证据")
    rows, exposure, seen = [],[],set()
    for row,panels in zip(samples,passes):
        require(not (set(row["open"]) & (set(index)|set(roots))), "组外编号冲突")
        merged, found = _fold(row,roots,index,panels,seen)
        rows.append(merged)
        exposure.append(dict(review=row["review"], discovered=sorted(found),
                             remaining=sorted(k for k,v in row["results"].items() if v[0]=="fail" and k not in found)))
    return rows,exposure


def audit(data):
    _shape(data,"experiment roots panels")
    raw = converge(data["experiment"])
    groups,index = _bindings(data["roots"],set(raw["cases"]))
    rows,exposure = _rows(data,data["roots"],index)
    grouped = _evaluate(dict(scope=raw["scope"],rounds=rows),groups,set(groups))
    history, stop = [],[]
    for src,rule in zip(raw["history"],grouped["history"]):
        stop = stop or sorted(set(src["stop"]+rule["stop"]))
        state = "停修待决" if stop else src["state"]
        history.append(dict(review=src["review"],state=state,stop=stop,
                            open=src["open"],roots=rule["open"],gaps=src["gaps"],
                            streak=0 if stop else src["streak"]))
        if "regression" in src:
            history[-1]["regression"] = src["regression"]
    return dict(history=history,discovery=exposure,raw=raw["history"],executed=False)
