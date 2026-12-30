"""按约束核对多来源入口清单及本版测试证据。"""
from convergence import _case, _fact, _names, _shape
from snapshot import require


def _source_entries(sources):
    _shape(sources, "requirements dispatch effects")
    names = set()
    for scan in sources.values():
        _shape(scan, "evidence entries")
        require(_fact(scan["evidence"]), "须注明实际盘点位置与范围")
        names.update(_names(scan["entries"]))
    require(names, "规则至少需要一个候选入口")
    return names


def _entry_cases(rule, name, entry):
    _shape(entry, "location normal counter excluded")
    require(_fact(entry["location"]), "入口缺定位")
    good, bad = _names(entry["normal"]), _names(entry["counter"])
    require(isinstance(entry["excluded"], str), "排除依据须为字符串")
    if entry["excluded"]:
        require(_fact(entry["excluded"]) and not (good or bad), "排除项须有依据且无用例")
        return set()
    require(good and bad and not good & bad, "入口须有不同的正常和反例检查")
    return {_case(rule, name, probe) for probe in good | bad}


def _inventory(rules):
    require(isinstance(rules, dict) and rules, "缺少业务规则")
    expected, excluded = set(), []
    for rule, row in rules.items():
        _shape(row, "basis sources entries")
        require(_fact(row["basis"]), "缺少需求依据")
        names = _source_entries(row["sources"])
        require(isinstance(row["entries"], dict) and row["entries"].keys() == names, "三向盘点的入口须逐一裁决")
        active = set()
        for name, entry in row["entries"].items():
            active.update(_entry_cases(rule, name, entry))
            if entry["excluded"]:
                excluded.append(_case(rule, name))
        require(active, "规则不能排除全部入口")
        expected.update(active)
    return expected, sorted(excluded)


def _unmapped(data):
    """与独立冻结清单对照，三份工作表同时漏掉的入口也须交代。"""
    anchors = data.get("anchors", {})
    require(isinstance(anchors, dict) and anchors.keys() <= data["rules"].keys(), "未知规则盘点基线")
    gaps = []
    for rule, row in data["rules"].items():
        if rule not in anchors:
            gaps.append(_case(rule, "缺独立盘点基线"))
            continue
        ref = anchors[rule]
        _shape(ref, "version entries previous evidence")
        require(ref["version"] == data["version"] and _fact(ref["evidence"]), "盘点基线版本或证据缺失")
        names = _names(ref["entries"]) | _names(ref["previous"])
        require(names, "独立盘点清单为空")
        gaps.extend(_case(rule, k) for k in names - row["entries"].keys())
    return sorted(gaps)


def coverage(data):
    _shape(data, "version rules results" + (" anchors" if "anchors" in data else ""))
    version = data["version"]
    require(_fact(version), "缺冻结版本")
    expected, excluded = _inventory(data["rules"])
    results = data["results"]
    require(isinstance(results, dict) and results.keys() <= expected, "含未知检查或排除项")
    failed, pending = [], expected - results.keys()
    for key, row in results.items():
        _shape(row, "version status evidence")
        require(row["version"] == version and _fact(row["evidence"]), "证据版本漂移或缺观察")
        require(row["status"] in ("pass", "fail", "pending"), "未知检查结果")
        if row["status"] == "fail":
            failed.append(key)
        if row["status"] == "pending":
            pending.add(key)
    unmapped = _unmapped(data)
    return dict(version=version, count=len(expected), failed=sorted(failed), pending=sorted(pending),
                excluded=excluded, unmapped=unmapped, ready=not (failed or pending or unmapped), executed=False)
