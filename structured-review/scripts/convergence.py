"""收敛实验只读核对。输入中的范围、结论、独立性和证据仍由审查者负责。"""
from round_checks import nonempty, placeholder
from snapshot import require
from sweep import sweep
from regression_gate import regression_gate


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


def _attempts(fixed, failed, attempts, missing):
	for k in fixed - missing:
		attempts[k] = attempts.get(k, 0)+1 if k in failed else 0
	for k in list(attempts):
		if k not in failed and k not in missing:
			del attempts[k]
	return sorted(k for k in failed if attempts.get(k, 0) >= 2)


class _Repairs:
	"""一批修复可分次补证，同一次失败只计一次。"""
	def __init__(self):
		self.waiting, self.attempts, self.swaps = set(), {}, set()
		self.broken = set()

	def check(self, row, previous, passed, version, failed, missing):
		tried = _names(row["attempted"])
		require(tried <= previous, "只能对上轮未解决反例记修复")
		require(not tried or row["version"] != version, "修复须提供变化后的版本")
		require(not self.waiting or row["version"] == version, "上批修复待验证，请先补证再换版")
		self.waiting.update(tried)
		self.broken.update(failed & passed)
		done = self.waiting - missing
		self.waiting.intersection_update(missing)
		stop = _attempts(done, failed, self.attempts, missing)
		swap = _cross(self.swaps, failed & self.broken, done - failed)
		if not self.waiting:
			self.broken.clear()
		return stop or swap


def _cross(swaps, broken, repaired):
	# 仅关联同批修好的项目和由通过转失败的项目，允许验证结果分次到达。
	for a in sorted(repaired):
		for b in sorted(broken):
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


def _trial(row, seen):
	"""独立性由人裁决。防止只改轮次、视角文字或复用同一观察。"""
	if "trial" not in row:
		return False
	trial = row["trial"]
	_shape(trial, "probe evidence")
	for key, value in trial.items():
		require(_fact(value), "须说明实际反查方式和独立记录")
		mark = (row["version"], key, " ".join(value.split()).casefold())
		require(mark not in seen, "同版重复证据或重复探针")
		seen.add(mark)
	return True


def _outstanding(row, cases, issues, holes):
	"""漏填不等于结案。外部缺陷和未测项分开继承，不能互相改名关闭。"""
	open_now, gaps = _names(row["open"]), _names(row["gaps"])
	require(not ((open_now | gaps) & cases), "组外编号与矩阵内检查冲突")
	closed = row.get("resolved", {})
	require(isinstance(closed, dict) and closed.keys() <= issues | holes, "只可关闭上轮组外未结项")
	require(all(_fact(e) for e in closed.values()), "关闭须有本版复核依据")
	require(not (closed.keys() & (open_now | gaps)), "同轮不能既开放又关闭")
	issues.difference_update(closed)
	holes.difference_update(closed)
	issues.update(open_now)
	holes.update(gaps)
	require(not issues & holes, "组外缺陷与缺口编号重复")


def _identity(row, scope, seen):
	options = "".join(" "+k for k in ("trial", "resolved", "regression") if k in row)
	_shape(row, "scope version review views results open gaps attempted"+options)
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
	if not _trial(row, seen):
		return 0
	return (streak if version == row["version"] else 0) + 1


def converge(data):
	_shape(data, "scope groups rounds")
	require(_fact(data["scope"]) and isinstance(data["rounds"], list), "缺范围或轮次")
	matrix, cases = inventory(data["groups"])
	return _evaluate(data, matrix, cases)


def _merge_regression(gate, cases, issues, holes, failed, missing):
	if gate is None:
		return
	keys = set(gate["expected"]) | set(gate["after"])
	require(not keys & (cases | issues | holes), "历史用例请用独立编号，避免与审查项重名")
	failed.update(gate["failed"])
	missing.update(gate["pending"])


def _continued(row, gate, streak):
	updated = regression_gate(row, row["version"], gate)
	# 上一轮没有测过新增必测项，不能与本轮组成两次完整验证。
	if updated and set(updated["expected"]) - set((gate or {}).get("expected", [])):
		streak = 0
	return updated, streak


def _evaluate(data, matrix, cases):
	seen, repairs, history, gate = set(), _Repairs(), [], None
	issues, holes = set(), set()
	previous, passed, known, version, stop, streak = set(), set(), set(), None, [], 0
	for row in data["rounds"]:
		gaps = _identity(row, data["scope"], seen)
		failed, missing = _results(row["results"], cases)
		_outstanding(row, cases, issues, holes)
		gate, streak = _continued(row, gate, streak)
		_merge_regression(gate, cases, issues, holes, failed, missing)
		failed |= issues
		gaps += sorted(missing) + sorted(holes)
		if not failed and not gaps and "trial" not in row:
			gaps.append("缺独立探针与执行记录")
		stop = stop or repairs.check(row, previous, passed, version, failed, missing)
		streak = _count(row, seen, failed, gaps, stop, version, streak)
		history.append(dict(review=row["review"], first=sorted(failed-known), open=sorted(failed),
							gaps=gaps, stop=stop, streak=streak, state=_state(stop, failed, gaps, streak)))
		known.update(failed)
		tracked = cases
		if gate:
			history[-1]["regression"] = gate
			tracked = cases | set(gate["expected"]) | set(gate["after"])
		previous, passed, version = failed | (previous & missing), tracked - failed - missing, row["version"]
	return dict(scope=data["scope"], inventory=matrix, cases=sorted(cases), history=history, executed=False)
