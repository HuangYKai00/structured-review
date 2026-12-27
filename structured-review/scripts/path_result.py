"""验证、回放和统计路径。"""
from snapshot import require

PLAN_NOTE = "仅生成验证计划。变体按搜索范围内的前置赋值和边计。未实测，不改变台账裁决。"
REASONS = {
	"guard": "已到达起点，但所有可达取值均不满足守卫",
	"unreachable": "未找到可行前序，请核对入口、连线和上游守卫",
	"terminal": "终点不再向外扩展",
	"max_steps": "受单条路径步数限制，不能判定更长路径",
	"max_paths": "已有可行路径，但超出路径条数限制",
	"time_ms": "超过生成时限，未完成搜索或选取",
	"work_limit": "达到内部搜索上限，未穷举其余状态",
}


def _describe(model, path, number=None, lookup=None):
	# 末步前态含守卫，不含写入。
	lookup = model["edges"] if lookup is None else lookup
	node, facts = model["start"], model["initial"].copy()
	ids, assumed, requirements, failures = [], {}, {}, {}
	for i, key in enumerate(path, 1):
		edge = lookup[key]
		require(edge["from"] == node, "路径断开")
		for name, value in edge.get("guard", {}).items():
			require(facts[name] in (None,value), "守卫冲突")
			if facts[name] is None:
				assumed[name] = facts[name] = value
		if number is None and i == len(path):
			return dict(before=facts, executed=False)
		facts.update(edge.get("set", {}))
		node = edge["to"]
		ids.append(edge["id"])
		requirements.update(dict.fromkeys(edge.get("requirements", [])))
		if edge.get("failure"):
			failures[edge["id"]] = None
	return dict(id=f"V{number:03}", edges=ids, end=node, terminal=node in model["terminals"],
				assumptions=assumed, requirements=list(requirements), failures=list(failures))


def _gap_reason(search, idx, source, frontier, reached):
	if search.interrupted == "time_ms":
		return "time_ms"
	if idx in search.witnesses:
		return "max_paths"
	if search.interrupted:
		return search.interrupted
	if source in search.terminals:
		return "terminal"
	if source in frontier:
		return "max_steps"
	return "guard" if source in reached else "unreachable"


def _gaps(search, covered, targets):
	frontier = search.frontier() if not search.interrupted else set()
	reached = {state[0] for state in search.prefix}
	for idx in sorted(targets - covered):
		edge = search.edges[idx]
		code = _gap_reason(search, idx, edge["from"], frontier, reached)
		yield dict(id=edge["id"], code=code, reason=REASONS[code])


def _limits(max_steps, max_paths, time_ms):
	limits = dict(max_steps=max_steps, max_paths=max_paths, time_ms=time_ms)
	for (name, value), cap in zip(limits.items(), (128, 512, 30000)):
		require(type(value) is int and 1 <= value <= cap, f"{name} 必须为 1 至 {cap} 的整数")
	return limits


def _stops(search, full, missing):
	stopped = ["max_steps"] if search.boundary or search.clipped() else []
	if full and missing:
		stopped.append("max_paths")
	if search.interrupted:
		stopped.append(search.interrupted)
	return stopped


def coverage_summary(model, paths, covered, gaps, count, total):
	mapped = {key for path in paths for key in path["requirements"]}
	return dict(total_edges=len(covered) + len(gaps), covered_edges=len(covered),
				reachable_variants=total, covered_variants=count, path_count=len(paths), executed=False,
				uncovered_requirements=[r for r in model["requirements"] if r not in mapped], note=PLAN_NOTE)


def details(data):
	return {k: data[k] for k in ("pairs", "witness") if k in data}


def plan(model, limits, paths, covered, gaps, stopped, count, total):
	return dict(summary=coverage_summary(model, paths, covered, gaps, count, total),
				limits=limits, stopped=stopped, paths=paths, uncovered=gaps, covered=covered)


def _result(model, search, limits, targets, chosen, visited):
	covered = {index for _, index in visited}
	total = sum(map(len, search.witnesses.values()))
	paths = [_describe(model, path, n) for n, path in enumerate(chosen, 1)]
	gaps = list(_gaps(search, covered, targets))
	ids = [search.edges[i]["id"] for i in sorted(covered)]
	stops = _stops(search, len(chosen) >= limits["max_paths"], len(visited) < total)
	return plan(model, limits, paths, ids, gaps, stops, len(visited), total)
