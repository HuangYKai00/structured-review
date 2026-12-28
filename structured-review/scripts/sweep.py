"""只对账同一约束下的入口和反例，不推断入口齐全或检查通过。"""
from round_checks import nonempty, placeholder
from snapshot import require


def _axis(values, field):
	require(isinstance(values, list) and values and all(map(nonempty, values)),
			f"{field} 须为非空名称数组")
	names = [v.strip() for v in values]
	require(len(set(names)) == len(names), f"{field} 名称重复")
	return names


def _observations(rows, entries, probes):
	require(isinstance(rows, list), "checked 须为数组")
	seen = set()
	for row in rows:
		require(isinstance(row, list) and len(row) == 3 and all(map(nonempty, row)),
				"checked 每项须为 [入口, 反例条件, 具体观察或定位]")
		entry, probe, fact = (v.strip() for v in row)
		require(entry in entries and probe in probes, "检查项不在本组范围")
		require((entry, probe) not in seen, "检查项重复，请合并同项证据")
		require(not placeholder(fact) and fact.casefold().strip("。.!！") not in
				("待验证", "待测", "未测", "未验证", "未执行", "pending", "excluded"),
				"缺少具体观察或定位，未测项请留空不填")
		seen.add((entry, probe))
	return seen


def sweep(data):
	require(isinstance(data, dict) and data.keys() <= {"entries", "probes", "checked"},
			"仅接受 entries、probes 和可选 checked")
	entries = _axis(data.get("entries"), "entries")
	probes = _axis(data.get("probes"), "probes")
	total = len(entries) * len(probes)
	require(total <= 4096, "组合过多，请按约束或模块分组，保留未查范围")
	seen = _observations(data.get("checked", []), set(entries), set(probes))
	remaining = {}
	for probe in probes:
		missing = [e for e in entries if (e, probe) not in seen]
		if missing:
			remaining[probe] = missing
	return dict(total=total, checked=len(seen), remaining=remaining, executed=False)
