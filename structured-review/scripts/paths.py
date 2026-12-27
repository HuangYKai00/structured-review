"""从布尔模型生成只读验证计划。"""
from time import monotonic

from path_search import _Search, MAX_STATES, MAX_EXPANSIONS
from path_selection import select_paths
from snapshot import require
from path_result import PLAN_NOTE, REASONS, _describe, _limits, coverage_summary, details, _result
from path_target import target_paths
from path_pairs import plan_pairs


def _options(search, focus, pairs, target, observe):
	require(type(pairs) is bool and not (pairs and target is not None), "相邻与目标模式互斥")
	require(isinstance(observe, (tuple, list)), "观察变量须为序列")
	if target is None:
		require(not observe, "观察变量须指定目标")
		require(not pairs or focus is None, "相邻覆盖须使用全图")
		return focus
	require(focus is None and any(e["id"] == target for e in search.edges), "目标边不存在或与范围冲突")
	require(all(isinstance(k, str) and k in search.positions for k in observe), "观察变量未声明")
	require(len(set(observe)) == len(observe), "观察变量重复")
	return {target}


def _walk(search, focus, conservative):
	targets = {i for i, e in enumerate(search.edges) if focus is None or e["id"] in focus}
	# 依赖不明时搜全图，仍只统计目标。
	narrowed = not conservative and len(targets) < len(search.edges)
	search.walk(targets if narrowed else None, capacity=MAX_STATES, expansions=MAX_EXPANSIONS)
	if focus is not None:
		search.witnesses = {i: v for i, v in search.witnesses.items() if i in targets}
	return targets


def generate_paths(model, *, max_steps=12, max_paths=32, time_ms=1000, clock=monotonic,
				   focus=None, conservative=False, pairs=False, target=None, observe=(), priority=None):
	limits = _limits(max_steps, max_paths, time_ms)
	search = _Search(model, max_steps, clock() + time_ms / 1000, clock)
	focus = _options(search, focus, pairs, target, observe)
	targets = _walk(search, focus, conservative)
	if target is not None:
		return target_paths(model, search, limits, targets, observe, priority)
	if pairs:
		return plan_pairs(model, search, limits, targets)
	chosen, visited = select_paths(search, max_paths, targets)
	if priority is None:  # 冻结手动路径格式；旧包已用 partial_end 标明局部路径。
		search.partial.clear()
	return _result(model, search, limits, targets, chosen, visited)


def compact_paths(result):
	paths = []
	for item in result["paths"]:
		short = dict(id=item["id"], edges=item["edges"])
		if item["assumptions"]:
			short["assumptions"] = item["assumptions"]
		if not item["terminal"]:
			short["partial_end"] = item["end"]
		paths.append(short)
	return dict(details(result),
				summary=result["summary"], limits=result["limits"], stopped=result["stopped"], paths=paths,
				uncovered={gap["id"]: gap["code"] for gap in result["uncovered"]})
