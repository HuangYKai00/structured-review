"""按实际执行分配差分额度，独立限制候选扫描与记录体积。"""
from collections import Counter, deque
from copy import deepcopy
from itertools import islice

from contract_checks import _value


def _paths(data, prefix=()):
    # 外层对象和内部叶子都能独立获得配额。限制容器宽度与深度。
    if len(prefix) >= 3:
        return
    if isinstance(data, dict):
        items = data.items()
    elif isinstance(data, list):
        items = enumerate(data)
    else:
        return
    for name, child in islice(items, 32):
        path = prefix+(name,)
        yield path, child
        yield from _paths(child, path)


def _replace(seed, path, value):
    result = deepcopy(seed)
    obj = result
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    return result


def _weave(sources):
    todo = deque(iter(x) for x in sources)
    while todo:
        stream = todo.popleft()
        item = next(stream, None)
        if item is not None:
            todo.append(stream)
            yield item


def _mutate(seed, path, value, neighbors, bounds):
    for x in neighbors(value, bounds):
        yield _replace(seed, path, x)


def _lanes(inputs, fresh, bounds, neighbors):
    groups = {}
    diversity = {}
    for sample in inputs[:32]:
        for path,value in islice(_paths(sample), 96):
            groups.setdefault(path, []).append(_mutate(sample, path, value, neighbors, bounds))
            diversity.setdefault(path, set()).add(_value(value))
    lanes = {}
    if fresh:
        known = {_value(c) for c in inputs}
        lanes[()] = (c for c in fresh if _value(c) not in known)
    for path in sorted(groups, key=lambda p:len(diversity[p])):
        lanes[path] = _weave(groups[path])
    return lanes


class Budget:
    def __init__(self, inputs, limit):
        self.seen = {_value(c) for c in inputs}
        self.count = Counter()
        self.turns = Counter()
        self.hits = Counter()
        self.used = 0
        self.limit = limit
        self.scans = 0
        self.ceiling = min(16384, max(128, limit*24))
        self.size = 0

    def choose(self, lanes):
        # 首轮找未测维度，变化项每四次最多插队一次。空耗的通道靠后。
        if self.used % 4 == 3:
            hot = [k for k in lanes if self.hits[k] > 0]
            if hot:
                return min(hot, key=lambda k:self.count[k])
        return min(lanes, key=lambda k:(self.count[k]+self.turns[k]//4,self.turns[k]))

    def next_case(self, lanes):
        while lanes and self.scans < self.ceiling:
            path = self.choose(lanes)
            case = next(lanes[path],None)
            if case is None:
                del lanes[path]
                continue
            self.scans += 1
            self.turns[path] += 1
            key = _value(case)
            if key not in self.seen:
                self.seen.add(key)
                return path, case, len(key)
        return None

    def observe(self, path, row):
        if self.used % 4 == 3 and self.hits[path]:
            self.hits[path] -= 1
        row["origin"] = "auto" if path else "fresh"
        row["path"] = list(path)
        if row["kind"] != "skip":
            self.used += 1
            self.count[path] += 1
        if row["kind"] in ("changed","opened","blocked"):
            self.hits[path] += 1


def allocate(inputs, fresh, bounds, limit, neighbors, run):
    lanes = _lanes(inputs, fresh, bounds, neighbors)
    budget = Budget(inputs, limit)
    rows = []
    limited = False
    while lanes:
        current = budget.next_case(lanes)
        if current is None:
            limited = bool(lanes)
            break
        path, case, size = current
        budget.size += size
        if budget.used == limit or budget.size > 2000000:
            limited = True
            break
        row = run(case)
        budget.observe(path, row)
        rows.append(row)
    return rows, limited, dict(limit=limit, scanned=budget.scans, ceiling=budget.ceiling,
                               spent=budget.used, skipped=len(rows)-budget.used)
