"""按业务规则交叉入口、条件与动作序列。命令行仅核对数据。"""
from copy import deepcopy
from itertools import product
import json

from convergence import _fact, _names, _shape
from snapshot import digest, require


def _value(value):
    # 精确比较 JSON 类型，避免 Python 把 True 和 1 判为相同。
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _labels(labels):
    require(_names(labels) and all("/" not in key for key in labels), "需要非空、无斜杠且唯一的标识")


def _expect(values, paths):
    require(isinstance(values, dict) and values.keys() == paths.keys(), "每条路径都须声明预期")
    for key, steps in paths.items():
        require(isinstance(values[key], list) and len(values[key]) == len(steps), "每一步都须有预期")
    return values


def _variants(variants, paths):
    require("normal" in variants and len(variants) > 1, "须有 normal 和至少一种变换")
    control = variants["normal"]
    _shape(control, "input expect")
    expected = {"normal": _expect(control["expect"], paths)}
    inputs = {_value(control["input"])}
    for name, variant in variants.items():
        if name == "normal":
            continue
        require(isinstance(variant, dict) and variant.get("relation") in ("same", "change"), "变换须为 same 或 change")
        if variant["relation"] == "same":
            _shape(variant, "input relation")
            expected[name] = expected["normal"]
        else:
            _shape(variant, "input relation expect")
            expected[name] = _expect(variant["expect"], paths)
            require(_value(expected[name]) != _value(expected["normal"]), "change 至少改变一步预期")
        value = _value(variant["input"])
        require(value not in inputs, "变换输入重复，请把初始条件也写进 input")
        inputs.add(value)
    return expected


def _plan(data):
    spec = {k: v for k, v in data.items() if k not in ("baseline", "candidate")}
    _shape(spec, "rule entries paths variants")
    entries, paths, variants = (spec[k] for k in ("entries", "paths", "variants"))
    require(_fact(spec["rule"]) and isinstance(paths, dict) and isinstance(variants, dict), "需要规则、路径和变换")
    for labels in (entries, list(paths), list(variants)):
        _labels(labels)
    require(len(entries) * len(paths) * len(variants) <= 4096, "超过 4096 个用例，请拆分")
    for steps in paths.values():
        require(isinstance(steps, list) and 1 <= len(steps) <= 32 and all(map(_fact, steps)), "路径需要 1 至 32 个动作")
    expected = _variants(variants, paths)
    return digest(dict(spec, entries=sorted(entries))), _expand(spec, expected)


def _expand(spec, expected):
    cases, size = {}, 0
    for entry, path, name in product(spec["entries"], spec["paths"], spec["variants"]):
        row = dict(entry=entry, path=path, variant=name, input=spec["variants"][name]["input"],
                   steps=spec["paths"][path], expect=expected[name][path])
        key = "/".join((entry, path, name))
        size += len(_value(row)) + len(key)
        require(size <= 2_000_000, "展开超过 200 万字符，请拆分")
        cases[key] = row
    return cases


def _check(case, row):
    _shape(row, "actual evidence")
    values, target = row["actual"], case["expect"]
    require(isinstance(values, list) and len(values) <= len(target), "实测步骤超出计划")
    require(_fact(row["evidence"]), "缺实际观察定位")
    for i, (actual, wanted) in enumerate(zip(values, target)):
        if _value(actual) != _value(wanted):
            return dict(status="失败", prefix=case["steps"][:i+1], expected=wanted,
                        actual=actual, evidence=row["evidence"])
    return dict(status="通过" if len(values) == len(target) else "待验证", evidence=row["evidence"])


def _evaluate(tag, cases, record):
    _shape(record, "plan version results")
    require(record["plan"] == tag and _fact(record["version"]), "计划指纹不符或缺运行版本")
    rows = record["results"]
    require(isinstance(rows, dict) and rows.keys() <= cases.keys(), "存在计划之外的用例")
    report = {k: _check(case, rows[k]) if k in rows else dict(status="待验证") for k, case in cases.items()}
    for key, result in report.items():
        control = key.rsplit("/", 1)[0] + "/normal"
        if key != control and report[control]["status"] != "通过":
            result["direct"] = result["status"]
            result["status"] = "对照失效"
    complete = all(r["status"] in ("通过", "失败") for r in report.values())
    return dict(version=record["version"], results=report, complete=complete,
                passed=all(r["status"] == "通过" for r in report.values()))


def _compare(before, after):
    require(before["version"] != after["version"], "修复前后版本相同，请用新候选对照")
    changes = {("通过", "通过"): "保持通过", ("失败", "通过"): "改善",
               ("失败", "失败"): "仍失败", ("通过", "失败"): "疑似回归"}
    return {k: changes.get((r["status"], after["results"][k]["status"]), "不可比")
            for k, r in before["results"].items()}


def contracts(data):
    require(isinstance(data, dict), "输入须为规则对象")
    tag, cases = _plan(data)
    out = dict(plan=tag, cases=cases, ready=False, executed=False)
    if "baseline" in data:
        prior = out["baseline"] = _evaluate(tag, cases, data["baseline"])
        out["ready"] = prior["passed"]
    if "candidate" in data:
        require("baseline" in out, "比较须有原版")
        current = out["candidate"] = _evaluate(tag, cases, data["candidate"])
        out["changes"] = _compare(out["baseline"], current)
        out["ready"] = out["baseline"]["complete"] and current["passed"]
    return out


def observe(spec, version, run):
    """仅供获准的隔离测试直接传入可信 Python 函数。不给函数传预期答案。"""
    require(callable(run) and _fact(version), "需要测试函数与运行版本")
    tag, cases = _plan(spec)
    results = {}
    for key, case in cases.items():
        task = deepcopy(case)
        del task["expect"]
        observed = run(task)
        if observed is not None:
            results[key] = deepcopy(observed)
            _check(case, results[key])
    return dict(plan=tag, version=version, results=results)
