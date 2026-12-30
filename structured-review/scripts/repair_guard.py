"""修复前固定反例与两侧保护样例，在原始版、上版、候选版比较实际状态。"""
from convergence import _fact, _names, _shape
from contract_checks import _value
from necessity import _concrete
from snapshot import digest, require


def _signature(row):
    _shape(row, "allowed state writes")
    require(type(row["allowed"]) is bool, "须记录业务决定")
    require(isinstance(row["writes"], list), "须记录本次实际副作用列表")
    return _value(row)


def _cases(cases):
    require(isinstance(cases, dict) and 3 <= len(cases) <= 4096, "每次检查需 3 至 4096 个样例")
    _names(list(cases))
    roles, inputs = {}, set()
    for key, row in cases.items():
        _shape(row, "role entry input expect")
        require(_fact(row["entry"]) and _fact(key), "入口或样例标识缺失")
        value = _value([row["entry"], row["input"]])
        require(value not in inputs, "同入口重复输入，初始状态也应写入 input")
        inputs.add(value)
        _signature(row["expect"])
        roles.setdefault(row["role"], set()).add(row["expect"]["allowed"])
    require(roles.keys() == {"target", "opposite", "neighbor"}, "需要目标、反向、相邻三类样例")
    require(len(roles["target"]) == 1, "相反目标应分组")
    require(roles["opposite"].isdisjoint(roles["target"]), "反向对照应得到相反决定")
    require(roles["neighbor"] == roles["target"], "相邻对照须有相同的预期决定")


def _observation(test, row, seen):
    _shape(row, "actual reached evidence")
    require(type(row["reached"]) is bool and _concrete(row["evidence"]), "缺触达或实测定位")
    locator = "".join(row["evidence"].split()).casefold()
    require(locator not in seen, "不同样例需要可区分的读回定位")
    seen.add(locator)
    if not row["reached"]:
        return None
    return _signature(row["actual"]) == _signature(test["expect"])


def _run(run, tag, cases, versions):
    _shape(run, "plan version results")
    version = run["version"]
    require(run["plan"] == tag and _concrete(version), "原计划或版本不符")
    require(version.strip() not in versions, "各轮不能复用同一版本")
    versions.add(version.strip())
    rows = run["results"]
    require(isinstance(rows, dict) and rows.keys() <= cases.keys(), "出现未登记观察")
    seen = set()
    return {k: _observation(t, rows[k], seen) if k in rows else None for k, t in cases.items()}


def _classify(old, prior, new):
    if None in (old, prior, new):
        return "缺证"
    if new:
        return "保持" if prior else "修复"
    if prior:
        return "疑似回归" if old else "复发"
    return "既有回归" if old else "原有失败"


def _control(role, old):
    if old is None:
        return "缺证"
    if role == "target":
        return "原版未复现" if old else "已复现"
    return "正常" if old else "原版对照失效"


def _grade(cases, runs):
    report = {}
    for key, test in cases.items():
        old, prior, new = (r[key] for r in runs)
        state = _control(test["role"], old)
        report[key] = dict(baseline=old, previous=prior, candidate=new, control=state,
                           change=_classify(old, prior, new),
                           passed=state in ("已复现", "正常") and prior is not None and new is True)
    return report


def repair_guard(data):
    require(isinstance(data, dict), "须提供修复核对对象")
    spec = {k: v for k, v in data.items() if k not in ("baseline", "previous", "candidate")}
    _shape(spec, "rule basis cases")
    require(_fact(spec["rule"]) and _fact(spec["basis"]), "需要规则与独立依据")
    cases = spec["cases"]
    _cases(cases)
    tag = digest(spec)
    out = dict(plan=tag, probes=list(cases), executed=False, ready=False)
    versions, runs = set(), {}
    for name in ("baseline", "previous", "candidate"):
        if name in data:
            runs[name] = _run(data[name], tag, cases, versions)
    if runs:
        require("baseline" in runs, "必须提供初始版本")
        original = runs["baseline"]
        prior = runs.get("previous", original)
        new = runs.get("candidate", dict.fromkeys(cases))
        out["results"] = _grade(cases, (original, prior, new))
        out["ready"] = all(row["passed"] for row in out["results"].values())
    return out
