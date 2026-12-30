"""在调用者已授权的探针中执行。命令行仅验记录，不导入外部项目。"""
from copy import deepcopy

from contract_checks import _value
from convergence import _shape
from counterexamples import counterexamples
from necessity import _concrete
from snapshot import digest, require
from property_check import original, findings
from semantic_inputs import plan


def _plan(spec):
    require(isinstance(spec, dict) and "run" not in spec, "只接受生成请求")
    return plan(spec) if 'samples' in spec else counterexamples(spec)


def _one(sample, expected, observe):
    # 先冻结期望。业务拒绝应在适配器内只捕获约定的异常并规范化。
    row = {"input": sample}
    try:
        row["expected"] = deepcopy(expected(deepcopy(sample)))
        _value(row["expected"])
        row["actual"] = deepcopy(observe(deepcopy(sample)))
        _value(row["actual"])
        row["status"] = "pass" if _value(row["actual"]) == _value(row["expected"]) else "fail"
    except Exception as exc:
        return dict(input=sample, status="error", error=type(exc).__name__)
    return row


def exercise(spec, version, basis, expected, observe):
    """生成后逐例调用，返回可 JSON 序列化的记录。输入与回调不得含秘密信息。"""
    require(callable(expected) and callable(observe) and expected is not observe, "期望与实现须分别提供")
    plan = _plan(spec)
    rows = {k:_one(c["input"], expected, observe) for k,c in plan["cases"].items()}
    return receipt(spec, version, basis, rows)


def receipt(spec, version, basis, rows):
    """非 Python 探针也可按相同格式提交观察。"""
    require(_concrete(version) and _concrete(basis), "缺版本或业务依据")
    plan = _plan(spec)
    body = dict(spec=deepcopy(spec), version=version, basis=basis, plan=plan["plan"],
                omitted=plan["omitted"], rows=deepcopy(rows))
    return dict(**body, stamp=digest(body))


def _validate_row(row, sample):
    require(isinstance(row, dict), "缺反例记录")
    if row.get("status") == "error":
        _shape(row, "input status error")
        require(_concrete(row["error"]), "缺错误类型")
    else:
        _shape(row, "input status actual expected")
        passed = _value(row["actual"]) == _value(row["expected"])
        require(row["status"] == ("pass" if passed else "fail"), "观察与状态不一致")
    require(_value(sample) == _value(row["input"]), "输入被替换")


def _validate(item):
    _shape(item, "spec version basis plan omitted rows stamp")
    rows = item["rows"]
    require(item == receipt(item["spec"], item["version"], item["basis"], rows), "记录指纹不符")
    cases = _plan(item["spec"])["cases"]
    require(isinstance(rows, dict) and rows.keys() == cases.keys(), "缺测或混入额外编号")
    for key, case in cases.items():
        _validate_row(rows[key], case["input"])
    return rows


def _changes(before, after):
    regressed, repaired = [], []
    for k, row in before.items():
        new = after[k]
        if "error" in (row["status"], new["status"]):
            continue
        require(_value(row["expected"]) == _value(new["expected"]), "复核不能修改期望")
        if row["status"] == "pass" and new["status"] == "fail":
            regressed.append(k)
        if row["status"] == "fail" and new["status"] == "pass":
            repaired.append(k)
    return regressed, repaired


def _summary(item, rows):
    bad = [k for k,r in rows.items() if r["status"] == "fail"]
    errors = [k for k,r in rows.items() if r["status"] == "error"]
    count = len(rows)-len(errors)
    complete = not errors and not item["omitted"] and rows["C000"]["status"] == "pass"
    return dict(plan=item["plan"], version=item["version"], measured=count,
                failures=bad, errors=errors, omitted=item["omitted"], complete=complete,
                clean=complete and not bad, stamp=item["stamp"])


def counter_check(data):
    """complete 仅指生成计划完整实测且种子有效，不能证明业务域覆盖完整。"""
    require(isinstance(data, dict) and "before" in data, "需首审记录 before")
    _shape(data, "before after" if "after" in data else "before")
    old = data["before"]
    first = _validate(old)
    report = _summary(old, first)
    if "after" not in data:
        return report
    new = data["after"]
    second = _validate(new)
    require(old["version"].strip() != new["version"].strip(), "复核版本未变")
    require(old["plan"] == new["plan"] and old["basis"] == new["basis"], "计划或依据漂移")
    regressed, repaired = _changes(first, second)
    attributes = original(first,second)
    partial = findings(attributes)
    fixed = [k for k,v in attributes.items() if v.get("repaired")]
    result = _summary(new, second)
    complete = report["complete"] and result["complete"]
    return dict(before=report, after=result, regressed=sorted(set(regressed)|set(partial)),
                repaired=repaired, properties=attributes, property_repairs=fixed,
                complete=complete, clean=complete and result["clean"])
