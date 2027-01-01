"""只读核对既定清单与两版实测记录，不推断缺陷归属。"""


def history_check(data):
    if not isinstance(data, dict) or set(data) != {"expected", "before", "after"}:
        raise ValueError("请提供 expected、before、after 三项")
    return reconcile(**data)


def _validate(expected, before, after):
    if not isinstance(expected, (list, tuple)):
        raise ValueError("应跑清单须为列表或元组")
    for rows in (before, after):
        if not isinstance(rows, dict) or any(
            state not in ("pass", "fail", "skip", "flaky", "unknown")
            for state in rows.values()
        ):
            raise ValueError("记录须为用例到 pass/fail/skip/flaky/unknown 的映射")
    _validate_keys(expected, before, after)


def _validate_keys(*groups):
    if any(not isinstance(key, str) or not key.strip() or key != key.strip()
           for rows in groups for key in rows):
        raise ValueError("用例键须为非空字符串")


def _plan(expected, before, after):
    _validate(expected, before, after)
    keys = set(expected)
    if len(keys) != len(expected):
        raise ValueError("应跑清单有重复用例")
    return keys


def reconcile(expected, before, after):
    keys = _plan(expected, before, after)
    transitions = {("pass", "pass"): "kept", ("pass", "fail"): "regressed",
                   ("fail", "pass"): "repaired", ("fail", "fail"): "still_failed"}
    result = {name: [] for name in transitions.values()}
    result.update(required=len(expected), executed=0, gaps={}, failed=[],
                  extra=sorted((set(before) | set(after)) - keys))
    result.update(pending=[], extra_results={})
    for key in [*expected, *result["extra"]]:
        old, new = before.get(key, "missing"), after.get(key, "missing")
        if key not in keys:
            result["extra_results"][key] = dict(before=old, after=new)
        if new in ("pass", "fail"):
            result["executed"] += int(key in keys)
        elif key in keys or key in after:
            result["pending"].append(key)
        if new == "fail":
            result["failed"].append(key)
        change = transitions.get((old, new))
        if change:
            result[change].append(key)
        elif key in keys:
            result["gaps"][key] = {"before": old, "after": new}
    return result
