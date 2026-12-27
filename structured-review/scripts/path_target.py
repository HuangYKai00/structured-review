"""按观察量保留目标最短见证。"""
from path_result import _result
from snapshot import require


def route(signals, *, adaptive=False, requested=False):
	"""提取前按已核实信号分流。"""
	fields = {"direct", "reliable", "recovery", "cross_module", "multi_guard", "bounded"}
	if adaptive:
		fields.update(("repeat", "existing", "explicit"))
	require(isinstance(signals, dict) and signals.keys() <= fields, "建模信号须为已知字段")
	require(all(type(v) is bool for v in signals.values()), "建模信号须为布尔值")
	return _route(signals.get, requested)


def _route(has, requested):
	if has("direct") and not has("explicit"):
		return "direct"
	if not has("reliable"):
		return "source"
	if any(map(has, ("cross_module","multi_guard","repeat"))):
		return "deep"
	if has("recovery"):
		return "local" if has("bounded") else "deep"
	if has("existing"):
		return "reuse"
	return "local" if requested or has("explicit") else "direct"


def _projection(search, state, guard, keys):
	# 守卫已成立，写入前保留未知值。
	_, known, truth = state
	values = []
	for key in keys:
		bit = 1 << search.positions[key]
		value = bool(truth & bit) if known & bit else guard.get(key)
		values.append(value)
	return tuple(values)


def _keys(examples, limit, priority):
	# 限额优先显式观察量，再补自动前态。
	if priority and len(examples) > limit:
		first = {}
		for state in examples:
			first.setdefault(state[:priority], state)
		return list(dict.fromkeys(first.values()) | dict.fromkeys(examples))[:limit]
	return list(examples)[:limit]


def target_paths(model, search, limits, targets, observe, priority=0):
	from path_selection import _record_variants

	index, = targets
	edge = search.edges[index]
	examples = {}
	for source, _ in search.witnesses.get(index, []):
		if search.expired():
			break
		values = _projection(search, source, edge.get("guard", {}), observe)
		# 广搜首次到达即最短，止于目标。
		examples.setdefault(values, search.prefix[source] + (index,))
	keys = _keys(examples, limits["max_paths"], priority)
	chosen = [examples[k] for k in keys]
	visited = set()
	for path in chosen:
		_record_variants(search, path, visited, targets)
	result = _result(model, search, limits, targets, chosen, visited)
	omitted = len(examples) - len(chosen)
	if not omitted and "max_paths" in result["stopped"]:
		result["stopped"].remove("max_paths")
	result["witness"] = dict(target=edge["id"], observe=list(observe),
							 before=[list(k) for k in keys], omitted=omitted)
	return result
