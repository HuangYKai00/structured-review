"""收敛实验只读核对。输入中的范围、结论、独立性和证据仍由审查者负责。"""
from round_checks import nonempty, placeholder
from snapshot import require
from sweep import sweep


def _names(values):
	require(isinstance(values, list) and all(nonempty(v) for v in values), "标识须为字符串数组")
	require(all(v == v.strip() for v in values) and len(values) == len(set(values)), "标识重复或含首尾空白")
	return set(values)


def _fact(v):
	return nonempty(v) and not placeholder(v) and v.strip().casefold() not in {"未测", "待验证", "pending"}


def _shape(row, keys):
	require(isinstance(row, dict) and set(row) == set(keys.split()), "字段须为 " + keys)


def inventory(groups):
	"""按约束合并正向、逆向、历史发现的入口，补齐每个条件和正常对照。"""
	require(isinstance(groups, dict) and groups, "需要同类组")
	cases, matrix = set(), {}
	for key, group in groups.items():
		_shape(group, "forward reverse history probes")
		sides = [_names(group[k]) for k in ("forward", "reverse", "history")]
		require(sides[0] and sides[1] and _names(group["probes"]), "缺正查、反查或反例")
		entries = sorted(set.union(*sides))
		probes = ["正常", *group["probes"]]
		sweep(dict(entries=entries, probes=probes))
		matrix[key] = dict(entries=entries, extra=sorted(set(entries)-sides[0]), probes=probes)
		cases.update(_case(key, e, p) for e in entries for p in probes)
		require(len(cases) <= 4096, "组合过多，请拆组")
	return matrix, cases


def _case(*parts):
	require(all(nonempty(s) and "/" not in s and s.strip() == s for s in parts), "名称不能为空或含斜杠")
	return "/".join(parts)


def _results(data, cases):
	require(isinstance(data, dict) and data.keys() <= cases, "未知检查项")
	failed, missing = set(), cases - data.keys()
	for key, row in data.items():
		require(isinstance(row, list) and len(row) == 2 and _fact(row[1]), "须填结果和实际证据")
		require(row[0] in ("pass", "fail", "pending"), "未知结果")
		if row[0] == "fail":
			failed.add(key)
		if row[0] == "pending":
			missing.add(key)
	return failed, missing


def _attempts(row, previous, failed, attempts, missing):
	fixed = _names(row["attempted"])
	require(fixed <= previous, "只能对上轮未解决反例记修复")
	for k in fixed - missing:
		attempts[k] = attempts.get(k, 0)+1 if k in failed else 0
	for k in list(attempts):
		if k not in failed and k not in missing:
			del attempts[k]
	return sorted(k for k in failed if attempts.get(k, 0) >= 2)


def _cross(swaps, before, after, tried):
	# 仅对明确尝试修复的项目和同轮由通过转失败的项目判交替。
	broken = after - before
	for a in tried - after:
		for b in broken:
			if (b, a) in swaps:
				return [b, a]
			swaps.add((a, b))
	return []


def _state(stop, failed, gaps, streak):
	if stop:
		return "停修待决"
	if failed:
		return "未收敛"
	if gaps:
		return "待验证"
	return "稳定收敛" if streak >= 2 else "初步收敛"


def _fresh(row, seen):
	# 只改审查编号、沿用所有视角和结果的，不构成第二次独立审查。
	identity = (row["version"], tuple(sorted(row["views"].items())),
				tuple(sorted((k, tuple(v)) for k, v in row["results"].items())))
	require(identity not in seen, "同版重复证据不能计为独立复验")
	seen.add(identity)


def _identity(row, scope, seen):
	_shape(row, "scope version review views results open gaps attempted")
	require(row["scope"] == scope, "范围发生变化，请分开统计")
	require(_fact(row["version"]) and _fact(row["review"]) and row["review"].strip() not in seen, "缺版本或独立审查编号重复")
	seen.add(row["review"].strip())
	views = row["views"]
	_shape(views, "forward failure reverse challenge")
	return [k for k, v in views.items() if not _fact(v)]


def _count(row, seen, failed, gaps, stop, version, streak):
	if failed or gaps or stop:
		return 0
	_fresh(row, seen)
	return (streak if version == row["version"] else 0) + 1


def converge(data):
	_shape(data, "scope groups rounds")
	require(_fact(data["scope"]) and isinstance(data["rounds"], list), "缺范围或轮次")
	matrix, cases = inventory(data["groups"])
	return _evaluate(data, matrix, cases)


def _evaluate(data, matrix, cases):
	seen, attempts, swaps, history = set(), {}, set(), []
	previous, passed, known, version, stop, streak = set(), set(), set(), None, [], 0
	for row in data["rounds"]:
		gaps = _identity(row, data["scope"], seen)
		failed, missing = _results(row["results"], cases)
		pending = _names(row["open"])
		require(not (pending & cases), "矩阵内反例不能再列为组外问题")
		failed |= pending
		gaps += sorted(missing) + sorted(_names(row["gaps"]))
		tried = _names(row["attempted"])
		require(not tried or row["version"] != version, "修复须提供变化后的版本")
		stop = stop or _attempts(row, previous, failed, attempts, missing)
		stop = stop or _cross(swaps, previous, failed & (passed | previous), tried - missing)
		streak = _count(row, seen, failed, gaps, stop, version, streak)
		history.append(dict(review=row["review"], first=sorted(failed-known), open=sorted(failed),
							gaps=gaps, stop=stop, streak=streak, state=_state(stop, failed, gaps, streak)))
		known.update(failed)
		previous, passed, version = failed | (previous & missing), cases - failed - missing, row["version"]
	return dict(scope=data["scope"], inventory=matrix, cases=sorted(cases), history=history, executed=False)
