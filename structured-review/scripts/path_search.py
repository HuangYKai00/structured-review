"""在可达赋值上搜索前缀和出口。"""
from collections import defaultdict, deque

# 即使时钟精度不足，也不能让分支组合耗尽内存。
MAX_STATES = 16384
MAX_EXPANSIONS = 65536


def _bits(values, positions):
	"""已知、真值双掩码区分未知和假。"""
	known = truth = 0
	for key, value in values.items():
		if value is not None:
			bit = 1 << positions[key]
			known |= bit
			if value:
				truth |= bit
	return known, truth


def _successor(state, rule):
	_, known, truth = state
	target, (required, yes), (written, ones) = rule
	if (truth ^ yes) & known & required:
		return None
	# 先按守卫约束未知量，再写入。
	return target, known | required | written, ((truth | yes) & ~written) | ones


def _reachable(graph, seeds, expired, *, adjacent=iter):
	seen = set(seeds)
	queue = deque(seen)
	while queue:
		if expired():
			return set()
		for node in adjacent(graph[queue.popleft()]):
			if node not in seen:
				seen.add(node)
				queue.append(node)
	return seen


def corridor(edges, targets, terminals, expired):
	"""忽略守卫，保留目标、上游及下游通向终点的边。"""
	forward, reverse = defaultdict(list), defaultdict(list)
	for edge in edges:
		if expired():
			return set()
		forward[edge["from"]].append(edge["to"])
		reverse[edge["to"]].append(edge["from"])
	before = _reachable(reverse, (edges[i]["from"] for i in targets), expired)
	after = _reachable(forward, (edges[i]["to"] for i in targets), expired)
	exits = _reachable(reverse, terminals, expired)
	return targets | {i for i, e in enumerate(edges)
					  if e["to"] in before or (e["from"] in after and e["to"] in exits)}


class _Search:
	def __init__(self, model, steps, deadline, clock):
		self.edges = model["edges"]
		self.terminals = set(model["terminals"])
		self.steps, self.deadline, self.clock = steps, deadline, clock
		self.positions = {key: n for n, key in enumerate(model["initial"])}
		self.start = (model["start"], *_bits(model["initial"], self.positions))
		self.prefix = {self.start: ()}
		self.rules = {}
		self.outgoing = defaultdict(list)
		self.incoming = defaultdict(list)
		self.witnesses = defaultdict(list)
		self.boundary = set()
		self.interrupted = None
		self.partial = set()

	def expired(self):
		if self.interrupted == "time_ms" or self.clock() >= self.deadline:
			self.interrupted = "time_ms"
			return True
		return False

	def _index(self, targets):
		keep = None if targets is None else corridor(self.edges, targets, self.terminals, self.expired)
		for index, edge in enumerate(self.edges):
			if self.expired():
				return
			if keep is not None and index not in keep:
				continue
			rule = (edge["to"], _bits(edge.get("guard", {}), self.positions),
					_bits(edge.get("set", {}), self.positions))
			self.rules[index] = rule
			self.outgoing[edge["from"]].append((index, rule))

	def _moves(self, state):
		if state[0] in self.terminals:
			return ()
		moves = self.outgoing[state[0]]
		if moves and len(self.prefix[state]) >= self.steps:
			self.boundary.add(state[0])
			return ()
		return moves

	def _advance(self, state, index, rule, queue, capacity):
		target = _successor(state, rule)
		if target is None:
			return
		if target not in self.prefix:
			if len(self.prefix) >= capacity:
				self.interrupted = "work_limit"
				return
			self.prefix[target] = self.prefix[state] + (index,)
			queue.append(target)
		# 目标已访问也保留本次动作，不能丢失重试及回环。
		self.witnesses[index].append((state, target))
		self.incoming[target].append((state, index))

	def walk(self, targets=None, *, capacity=MAX_STATES, expansions=MAX_EXPANSIONS):
		self._index(targets)
		queue = deque([self.start])
		while queue and not self.interrupted:
			state = queue.popleft()
			for index, rule in self._moves(state):
				if self.interrupted or self.expired():
					return
				if not expansions:
					self.interrupted = "work_limit"
					return
				expansions -= 1
				self._advance(state, index, rule, queue, capacity)

	def exits(self):
		"""反向搜索最短可行出口。"""
		ends = {state: () for state in self.prefix if state[0] in self.terminals}
		queue = deque(ends)
		while queue:
			target = queue.popleft()
			# 每个候选至少已用一步，超长后缀不能参与任何拼接。
			if len(ends[target]) >= self.steps - 1:
				continue
			for source, index in self.incoming[target]:
				if self.expired():
					return {}
				if source not in ends:
					ends[source] = (index,) + ends[target]
					queue.append(source)
		return ends

	def candidate(self, prefix, index, target, ends):
		path = prefix + (index,)
		complete = target in ends and len(path) + len(ends[target]) <= self.steps
		if complete:
			path += ends[target]
		return not complete, len(path), path

	def candidates(self, ends):
		for index, options in self.witnesses.items():
			best = None
			for source, target in options:
				if self.expired():
					return
				candidate = self.candidate(self.prefix[source], index, target, ends)
				if best is None or candidate < best:
					best = candidate
			yield best

	def clipped(self):
		if not self.partial or self.interrupted:
			return False
		ends = (s for s in self.prefix if s[0] in self.terminals)
		reachable = _reachable(self.incoming, ends, self.expired, adjacent=lambda rows: (s for s,_ in rows))
		return bool(self.partial & reachable)

	def frontier(self):
		# 边界后的状态不得推定为守卫冲突。
		def targets(moves):
			return (r[0] for _,r in moves if r[0] not in self.terminals)

		return _reachable(self.outgoing, self.boundary, self.expired, adjacent=targets)
