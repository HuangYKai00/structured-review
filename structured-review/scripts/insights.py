"""按模型中的依赖关系定位候选路径，保留原 patterns 调用入口。"""
from collections import defaultdict

from history_patterns import patterns
from snapshot import require
from round_checks import nonempty as _text


def _propagate(callers, seeds, *, roots=False):
	# 多源 BFS，最短链与未知依赖根使用同一访问顺序。
	queue = sorted(seeds)
	paths = {k: k if roots else [k] for k in queue}
	for node in queue:
		for caller in sorted(callers[node]):
			if caller not in paths:
				paths[caller] = paths[node] if roots else [*paths[node], caller]
				queue.append(caller)
	return paths


def _dependencies(modules, changed, gaps):
	callers, unknown = defaultdict(list), set()
	for caller, deps in modules.items():
		if deps is None:
			unknown.add(caller)
			continue
		for target in deps:
			callers[target].append(caller)
	gaps.extend(f"变更模块 {m} 未在模型中声明" for m in sorted(changed-modules.keys()))
	gaps.extend(f"模块 {m} 的依赖未知" for m in sorted(unknown))
	return _propagate(callers, changed & modules.keys()), _propagate(callers, unknown, roots=True)


def _dependency_gaps(key, modules, uncertain, gaps):
	if not modules:
		gaps.append(f"{key} 未映射模块")
	roots = sorted({uncertain[name] for name in modules if name in uncertain})
	if roots:
		gaps.append(f"{key} 关联的 {'、'.join(roots)} 依赖未声明，不能排除其他影响")


def _affected_edges(edges, known, uncertain, gaps):
	affected = []
	mapped = set()
	for edge in edges:
		key, modules = edge["id"], edge["modules"]
		_dependency_gaps(key, modules, uncertain, gaps)
		mapped.update(modules)
		if known.keys().isdisjoint(modules):
			continue
		affected.append(key)
		if not _text(edge.get("evidence")):
			gaps.append(f"{key} 缺少边证据")
		if not edge.get("requirements"):
			gaps.append(f"{key} 缺少需求映射")
	gaps.extend(f"受影响模块 {m} 未直接关联模型边" for m in sorted(known.keys() - mapped))
	return affected


def impact_scope(model, changes):
	"""先求变更闭包，供生成器在路径预算内优先覆盖关联边。"""
	require(isinstance(changes, list) and changes and all(map(_text, changes)), "须提供变更模块名称列表")
	gaps, changed = [], set(changes)
	known, uncertain = _dependencies(model["modules"], changed, gaps)
	affected = _affected_edges(model["edges"], known, uncertain, gaps)
	return dict(changed=sorted(changed), affected_modules=list(known), chains=known,
				affected_edges=affected, gaps=list(dict.fromkeys(gaps)))


def _affected_paths(generated, affected, gaps):
	wanted, paths, seen = set(affected), [], set()
	for n, path in enumerate(generated["paths"], 1):
		hits = [key for key in path["edges"] if key in wanted]
		if not hits:
			continue
		seen.update(hits)
		key = path.get("id", f"V{n:03d}")
		end, terminal = path.get("end"), path.get("terminal")
		if terminal is False:
			gaps.append(f"{key} 止于 {end or '未知状态'}，未到达终点")
		elif terminal is not True or not _text(end):
			gaps.append(f"{key} 缺少终点信息")
		paths.append(dict(id=key, edges=list(path["edges"]), end=end, terminal=terminal,
						  hits=hits, assumptions=dict(path.get("assumptions", {}))))
	return paths, seen


def impact(model, generated, changes, *, scope=None):
	if scope is None:
		scope = impact_scope(model, changes)
	else:
		require(isinstance(changes, list) and all(map(_text, changes)) and sorted(set(changes)) == scope["changed"],
				"影响范围与变更模块不一致")
	affected, gaps = scope["affected_edges"], list(scope["gaps"])
	paths, seen = _affected_paths(generated, affected, gaps)
	missing = {row["id"]: row for row in generated["uncovered"]}
	uncovered = [dict(missing.get(k, {"id": k, "reason": "未生成关联路径"})) for k in affected if k not in seen]
	return dict(scope, affected_paths=paths, uncovered=uncovered, gaps=gaps,
				notice="仅按已声明依赖定位候选路径，未执行验证，未扩大复审范围。")
