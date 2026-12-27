"""按事件顺序核对身份和状态，不回填旧版 attempt。"""
from collections import Counter

from lifecycle import ACTIONS, check_event
from snapshot import require
from validate import KEYS, LEVELS, SOURCES, fields, fingerprint, nonempty
from verdict import DEFECT


def strings(value):
	return isinstance(value, list) and all(map(nonempty, value))


def issues(row):
	items = row.get("issues") if isinstance(row, dict) else None
	return items if isinstance(items, list) else []


def round_events(issue, revision):
	# 使用累计历史中的原始位置，不能从当前轮次重新编号。
	return ((n, e) for n, e in enumerate(issue["history"], 1) if e["round"] == revision)


def _continues(before, after, revision):
	if not isinstance(before, list) or not isinstance(after, list) or after[:len(before)] != before:
		return False
	return all(isinstance(e, dict) and e.get("round") == revision for e in after[len(before):])


def identified(row):
	return (i for i in issues(row) if isinstance(i, dict) and nonempty(i.get("id")))


def history_conflicts(previous, row):
	old = {i["id"]: i for i in identified(previous)}
	gaps = []
	for item in identified(row):
		key = item["id"]
		prior = old.pop(key, {})
		if prior and any(prior.get(k) != item.get(k) for k in ("first", "fingerprint")):
			gaps.append(f"{key}.first/fingerprint")
		if not _continues(prior.get("history", []), item.get("history"), row.get("revision")):
			gaps.append(f"{key}.history")
	return gaps + [f"{key}.id" for key in old]


def _event(event, item):
	if "observation" in event:
		require(event.keys() == {"observation", "round"}, "observation/action")
		action, finding = "observation", event["observation"]
	else:
		action = check_event({k: v for k, v in event.items() if k != "round"}, archived=True)
		require(event["id"] == item["id"], "id")
		if action != "reclassify":
			return action, None
		finding = event["finding"]
	require(isinstance(finding, dict), action)
	fields(finding, "level grade source evidence")
	require(finding["level"] in LEVELS and finding["source"] in SOURCES, "level/source")
	require(finding["grade"] in ("E0", "E1", "E2", "E3"), "grade")
	require(fingerprint(finding) == item["fingerprint"], "fingerprint")
	require(strings(finding.get("check_ids", [])), "check_ids")
	if "severity_basis" in finding:
		fields(finding["severity_basis"], "evidence")
	return action, finding


def _steps(item, revision):
	history, first = item.get("history"), item.get("first")
	require(isinstance(history, list) and history, "history")
	require(type(first) is int and first > 0, "first")
	previous = first
	for index, event in enumerate(history):
		path = f"history[{index}]"
		require(isinstance(event, dict), path)
		n = event.get("round")
		require(type(n) is int and previous <= n <= revision, path + ".round")
		require(index or (n == first and "observation" in event), path + ".observation/first")
		previous = n
		try:
			action, finding = _event(event, item)
		except ValueError as error:
			raise ValueError(f"{path}.{error}") from error
		yield path, event, action, finding


def _matches(item, current, state, linked):
	require(state == item.get("state"), "state/history")
	for field in ("level", "source", "grade", "evidence"):
		require(current[field] == item.get(field), field + "/history")
	if current["level"] in DEFECT | {"R"}:
		require(current.get("blocking", False) == item.get("blocking", False), "blocking/history")
	ids = item.get("check_ids", [])
	require(strings(ids) and linked.issubset(ids), "history/check_ids")


def _trace(item, revision, totals):
	state, attempt, current = "open", 0, None
	for path, event, action, finding in _steps(item, revision):
		this_round = event["round"] == revision
		if current is None or action == "reclassify":
			require(state == "open", path + ".state")
			current = finding
			linked = set(finding.get("check_ids", []))
		elif action == "observation":
			require(state in ("open", "verifying") and finding["level"] == current["level"], path + ".observation")
			totals["重复"] += int(this_round)
			linked.update(finding.get("check_ids", []))
		else:
			allowed, target = ACTIONS[action]
			require(state in allowed, path + "." + action)
			attempt += int(action == "fixed")
			require(event.get("attempt", attempt) == attempt, path + ".attempt")
			if action == "reopen" and state == "closed" and this_round:
				totals["复发"] += 1
			state = target
	_matches(item, current, state, linked)


def _identity_gaps(item):
	keys = "id state level fingerprint title grade evidence source " + KEYS
	gaps = [k for k in keys.split() if not nonempty(item.get(k))]
	if type(item.get("failures")) is not int or item["failures"] < 0:
		gaps.append("failures")
	defect = "level" not in gaps and item["level"] in DEFECT
	if (defect or "blocking" in item) and type(item.get("blocking")) is not bool:
		gaps.append("blocking")
	return gaps


def issue_gaps(item, revision, totals=None):
	if not isinstance(item, dict):
		return ["issue"]
	gaps = _identity_gaps(item)
	if not gaps:
		try:
			require(fingerprint(item) == item["fingerprint"], "fingerprint")
			_trace(item, revision, totals if totals is not None else Counter())
		except ValueError as error:
			gaps.append(str(error))
	return gaps
