"""单处文本变异与两版检查对照。只处理内存数据，不编译或执行输入。"""
from hashlib import sha256

from convergence import _fact, _names, _shape
from snapshot import digest, require


def _plan(data):
    spec = {k: v for k, v in data.items() if k not in ("baseline", "mutant", "equivalence")}
    _shape(spec, "source before after checks")
    source, old, new = (spec[k] for k in ("source", "before", "after"))
    require(all(isinstance(s, str) for s in (source, old, new)), "变异只接受原文和替换文本")
    require(len(source) + len(new) <= 1_000_000 and old.strip() and old != new, "输入过大或无实际变更")
    start = source.find(old)
    require(start >= 0 and source.find(old, start + 1) < 0, "须定位唯一一处原文，必要时带上相邻行")
    checks = sorted(_names(spec["checks"]))
    require(0 < len(checks) <= 4096, "应给出 1 至 4096 个不同的检查编号")
    changed = source[:start] + new + source[start + len(old):]
    return dict(source=changed, original=sha256(source.encode()).hexdigest(),
                version=sha256(changed.encode()).hexdigest(), plan=digest(dict(spec, checks=checks)),
                executed=False)


def _rows(data, key, plan, version):
    if key not in data:
        return {}
    record = data[key]
    _shape(record, "plan version results")
    require(record["plan"] == plan and record["version"] == version, "变异计划或实际文件摘要不符")
    results = record["results"]
    require(isinstance(results, dict) and results.keys() <= set(data["checks"]), "含未登记检查")
    for item in results.values():
        _shape(item, "status evidence")
        require(item["status"] in ("pass", "fail", "pending", "error") and _fact(item["evidence"]),
                "需要检查结果和真实证据定位")
    return {name: item["status"] for name, item in results.items()}


def _judge(base, changed):
    # 原版自身未通过时不能把变异版断言失败计入检出。
    if "error" in base.values() or "error" in changed.values():
        return "夹具错误"
    if "fail" in base.values():
        return "基准失败"
    if "pending" in base.values():
        return "未测"
    if "fail" in changed.values():
        return "检出"
    return "未测" if "pending" in changed.values() else "存活"


def _equivalent(data, out):
    if "equivalence" not in data:
        return "待核"
    row = data["equivalence"]
    _shape(row, "plan decision evidence")
    require(row["plan"] == out["plan"] and _fact(row["evidence"]), "等价裁决缺少同组依据")
    require(row["decision"] in ("equivalent", "different"), "等价判断无效")
    if row["decision"] == "different":
        return "有据不等价"
    require(out["status"] == "存活", "等价判断需完整对照，检出冲突须先核实")
    return "有据等价"


def _positions(base, changed, state):
    return sorted(k for k in base if state in (base[k], changed[k]))


def mutation(data):
    require(isinstance(data, dict), "需要变异请求对象")
    out = _plan(data)
    base = _rows(data, "baseline", out["plan"], out["original"])
    changed = _rows(data, "mutant", out["plan"], out["version"])
    for key in data["checks"]:
        base.setdefault(key, "pending")
        changed.setdefault(key, "pending")
    out["status"] = _judge(base, changed)
    out["pending"] = _positions(base, changed, "pending")
    out["errors"] = _positions(base, changed, "error")
    out["baseline_failed"] = sorted(k for k in base if base[k] == "fail")
    out["detected"] = sorted(k for k in changed if changed[k] == "fail") if out["status"] == "检出" else []
    out["equivalence"] = _equivalent(data, out)
    return out
