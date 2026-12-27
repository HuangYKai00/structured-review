"""按真实前态枚举可行相邻对。"""
from itertools import pairwise

from path_result import _result
from path_search import MAX_EXPANSIONS, _successor
from path_selection import _choose, _variants


def _witness(search, prefix, middle, second, rule, ends):
	target = _successor(middle, rule)
	if target is None:
		return None
	return search.candidate(prefix, second, target, ends)


def _pairs(search, ends, feasible, blocked, unknown):
	# 限制组合总数，步数不足不判冲突。
	budget = MAX_EXPANSIONS
	for first, options in search.witnesses.items():
		for source, middle in options:
			if search.expired():
				return
			prefix = search.prefix[source] + (first,)
			for second, rule in search.outgoing[middle[0]]:
				if search.expired():
					return
				if not budget:
					search.interrupted = "work_limit"
					return
				budget -= 1
				key = first, second
				if len(prefix) >= search.steps:
					unknown.add(key)
				elif candidate := _witness(search, prefix, middle, second, rule, ends):
					feasible[key] = min(candidate, feasible.get(key, candidate))
				else:
					blocked.add(key)


def _details(search, groups):
	out = {"omitted": {}}
	for name, items in groups.items():
		out[name] = [[search.edges[i]["id"], search.edges[j]["id"]] for i, j in sorted(items)[:32]]
		if len(items) > 32:
			out["omitted"][name] = len(items) - 32
	return out


def _report(search, result, chosen, feasible, blocked, unknown):
	# 仅穷举所有前态后才可判冲突。
	covered = {key for path in chosen for key in pairwise(path)}
	available = covered.union(feasible)
	missing = available - covered
	stopped = result["stopped"]
	if unknown - available and "max_steps" not in stopped:
		stopped.append("max_steps")
	if missing and len(chosen) == result["limits"]["max_paths"] and "max_paths" not in stopped:
		stopped.append("max_paths")
	if search.interrupted:
		unknown.update(blocked)
	details = _details(search, dict(uncovered=missing, conflicts=blocked - available - unknown,
									uncertain=unknown - available))
	result["pairs"] = dict(total=len(available), covered=len(covered), truncated=stopped.copy(), **details)
	return result


def plan_pairs(model, search, limits, targets):
	feasible, blocked, unknown = {}, set(), set()
	limit = limits["max_paths"]
	ends = search.exits()
	if not search.interrupted:
		_pairs(search, ends, feasible, blocked, unknown)
	candidates = set(search.candidates(ends)).union(feasible.values())
	chosen = _choose(search, candidates, limit, targets, adjacent=True)
	visited = _variants(search, ends, targets, chosen, limit)
	if blocked and search.boundary and not search.interrupted:
		# 其他分支的步数耗尽不影响这里已穷举的守卫判定。
		frontier = search.frontier()
		unknown.update(key for key in blocked if search.edges[key[0]]["from"] in frontier)
	result = _result(model, search, limits, targets, chosen, visited)
	return _report(search, result, chosen, feasible, blocked, unknown)
