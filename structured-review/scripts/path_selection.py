"""优先覆盖目标边，再按前置赋值补足变体。"""
from heapq import heapify, heappop, heappush
from itertools import pairwise
from path_search import _successor


def _rank(search, candidates, score):
	queue = []
	for candidate in candidates:
		if search.expired():
			return []
		queue.append((score(candidate[2]), candidate))
	heapify(queue)
	return queue


def _choose(search, candidates, limit, targets, adjacent=False):
	"""覆盖增益只减不增，按需重算堆顶。平局依次优先完整、短、声明靠前。"""
	covered, pairs, chosen = set(), set(), []
	if adjacent:
		failures = {i for i, e in enumerate(search.edges) if e.get("failure")}

	def score(path):
		new = targets.intersection(path) - covered
		if adjacent:
			return -len(new), -len(new & failures), -len(set(pairwise(path)) - pairs)
		return (-len(new),)

	queue = _rank(search, candidates, score)
	while queue and len(chosen) < limit and not search.expired():
		previous, candidate = heappop(queue)
		path = candidate[2]
		actual = score(path)
		if not any(actual):
			continue
		if previous != actual:
			heappush(queue, (actual, candidate))
		else:
			chosen.append(path)
			covered.update(path)
			if adjacent:
				pairs.update(pairwise(path))
	return chosen


def _record_variants(search, path, visited, targets, ends=()):
	state = search.start
	for index in path:
		if index in targets:
			visited.add((state, index))
		state = _successor(state, search.rules[index])
	if ends and state[0] not in search.terminals:
		search.partial.add(state)


def _variants(search, ends, targets, chosen, limit):
	"""在已选路径后补齐同边异状态。相同赋值的空转不重复枚举。"""
	visited = set()
	for path in chosen:
		_record_variants(search, path, visited, targets, ends)
	for index, options in search.witnesses.items():
		for source, target in options:
			if len(chosen) >= limit or search.expired():
				return visited
			if (source, index) not in visited:
				path = search.candidate(search.prefix[source], index, target, ends)[2]
				chosen.append(path)
				_record_variants(search, path, visited, targets, ends)
	return visited


def select_paths(search, limit, targets):
	if search.interrupted == "time_ms":
		return [], set()
	ends = search.exits()
	chosen = _choose(search, set(search.candidates(ends)), limit, targets)
	visited = _variants(search, ends, targets, chosen, limit)
	return chosen, visited
