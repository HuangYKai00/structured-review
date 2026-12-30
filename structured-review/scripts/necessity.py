"""从同一写入点反查每个必要条件及其豁免范围。仅核对传入的 JSON。"""
from itertools import product

from contract_checks import _check, _labels, _value
from convergence import _fact, _shape
from snapshot import digest, require


def _concrete(value):
    return _fact(value) and "".join(value.split()).casefold() not in {
        "todo", "tbd", "none", "true", "false", "待补", "未执行", "待执行", "已通过", "同上", "略"}


def _spec(data):
    require(isinstance(data, dict), "需要必要条件检查对象")
    spec = {k: v for k, v in data.items() if k != "run"}
    _shape(spec, "version rule write entries required exceptions")
    require(all(_concrete(spec[k]) for k in ("version", "rule", "write")), "缺版本、规则或写入点")
    exceptions = spec["exceptions"]
    require(isinstance(exceptions, dict), "无豁免请显式给出空对象")
    _labels(spec["entries"])
    _labels(spec["required"])
    _labels([*spec["required"], *exceptions])
    require(all(map(_concrete, [*spec["entries"], *spec["required"], *exceptions])), "名称不能是占位符")
    for item in exceptions.values():
        _shape(item, "waive basis")
        _labels(item["waive"])
        require(set(item["waive"]) <= set(spec["required"]) and _concrete(item["basis"]), "豁免须指明条件和依据")
    return spec


def _case(spec, entry, exception, missing):
    override = spec["exceptions"].get(exception, {"waive": [], "basis": spec["rule"]})
    allowed = missing is None or missing in override["waive"]
    state = dict(required={k: k != missing for k in spec["required"]}, exception=exception)
    group = entry + ("/except/" + exception if exception else "")
    suffix = "/drop/" + missing if missing else "/normal"
    controls = [group + "/normal"] if missing else []
    if exception:
        controls.append(entry + suffix)
    expected = dict(allowed=allowed, writes=[spec["write"]] if allowed else [])
    return group + suffix, dict(entry=entry, input=state, expect=expected, basis=override["basis"], controls=controls)


def _plan(spec):
    modes = [None, *spec["exceptions"]]
    drops = [None, *spec["required"]]
    require(len(spec["entries"]) * len(modes) * len(drops) <= 4096, "超过 4096 例，请拆分")
    cases, size = {}, 0
    for args in product(spec["entries"], modes, drops):
        key, case = _case(spec, *args)
        size += len(key) + len(_value(case))
        require(size <= 2_000_000, "展开超过 200 万字符，请拆分")
        cases[key] = case
    return digest(dict(spec=spec, cases=cases)), cases


def _observe(case, row, write, seen):
    require(isinstance(row, dict) and type(row.get("reached")) is bool, "须明确是否抵达决策点")
    _shape(row, "reached input allowed writes evidence" if row["reached"] else "reached evidence")
    proof = row["evidence"]
    require(_concrete(proof), "缺独立观察定位")
    identity = "".join(proof.split()).casefold()
    require(identity not in seen, "证据定位重复，每例须独立读回")
    seen.add(identity)
    if not row["reached"]:
        return dict(status="不可达", evidence=proof)
    if _value(row["input"]) != _value(case["input"]):
        return dict(status="初态不符", actual=row["input"], evidence=proof)
    require(type(row["allowed"]) is bool and isinstance(row["writes"], list), "须提供实际决策与读回的写入清单")
    actual = dict(allowed=row["allowed"], writes=row["writes"])
    return _check(dict(steps=[write], expect=[case["expect"]]), dict(actual=[actual], evidence=proof))


def _results(spec, tag, cases, run):
    _shape(run, "plan version results")
    require(run["plan"] == tag and run["version"] == spec["version"], "计划指纹或运行版本不符")
    rows = run["results"]
    require(isinstance(rows, dict) and rows.keys() <= cases.keys(), "存在计划外用例")
    seen, report = set(), {}
    # 先生成普通组，再生成豁免组。对照失效须传递到依赖它的后续判断。
    for key, case in cases.items():
        result = _observe(case, rows[key], spec["write"], seen) if key in rows else dict(status="待验证")
        invalid = [k for k in case["controls"] if report[k]["status"] != "通过"]
        if invalid:
            result.update(direct=result["status"], status="对照失效", invalid=invalid)
        report[key] = result
    return report


def necessity(data):
    spec = _spec(data)
    tag, cases = _plan(spec)
    out = dict(plan=tag, cases=cases, ready=False, executed=False)
    if "run" in data:
        report = out["results"] = _results(spec, tag, cases, data["run"])
        out["ready"] = all(row["status"] == "通过" for row in report.values())
    return out
