"""按节点和触发条件归组可追溯的漏检、复发。"""
from collections import defaultdict

from history_events import history_conflicts, identified, issue_gaps, round_events
from snapshot import require
from round_checks import nonempty
from verdict import DEFECT


def _identified(row, revision, invalid, gaps):
	# 同轮编号、指纹冲突时，双方都不归入统计。
	seen, roots = set(), {}
	for n, issue in enumerate(row["issues"]):
		key = issue.get("id") if isinstance(issue, dict) else None
		missing = issue_gaps(issue, revision)
		valid_id = nonempty(key)
		if valid_id and key in seen:
			missing.append("id 重复")
		if not missing and issue["fingerprint"] in roots:
			missing.append("fingerprint 重复")
			invalid.add(roots[issue["fingerprint"]])
		if missing:
			label = key if valid_id else f"issues[{n}]"
			gaps.append(f"{label} 第 {revision} 轮历史缺失或冲突 {'、'.join(missing)}")
			if valid_id:
				invalid.add(key)
			continue
		seen.add(key)
		roots[issue["fingerprint"]] = key
		yield issue


def _events(history, gaps):
	# 沿用累计历史的事件位置，缺失轮次不得从后续记录反推。
	result, invalid, previous = defaultdict(list), set(), {}
	for revision, row in enumerate(history, 1):
		require(isinstance(row, dict) and type(row.get("revision")) is int and row["revision"] == revision,
				"只接受同一功能自首轮起的连续台账")
		for conflict in history_conflicts(previous, row):
			gaps.append(f"第 {revision} 轮历史冲突 {conflict}")
			invalid.add(conflict.rsplit(".", 1)[0])
		previous = row
		if not isinstance(row.get("issues"), list):
			gaps.append(f"第 {revision} 轮缺少问题列表")
			continue
		for issue in _identified(row, revision, invalid, gaps):
			for entry in round_events(issue, revision):
				result[issue["id"]].append(entry)
	return {k: v for k, v in result.items() if k not in invalid}


def _miss(finding, ref, gaps):
	if finding["source"] != "漏检" or finding["level"] not in DEFECT:
		return None
	if finding["grade"] not in ("E2", "E3"):
		gaps.append(f"{ref['id']} 第 {ref['round']} 轮漏检缺少 E2/E3 证据")
		return None
	if ref["action"] == "reclassify":
		return dict(ref, finding_evidence=finding["evidence"])
	return ref


def _trace(key, events, gaps):
	miss = verified = None
	reopened = []
	for position, event in events:
		action = event.get("action", "observation")
		ref = dict(id=key, round=event["round"], event=position, action=action,
				   evidence=event.get("observation", event).get("evidence"))
		if action == "reclassify":
			miss = _miss(event["finding"], ref, gaps)
		elif position == 1:
			# 首条 observation 的轮次已由 issue_gaps 核对。
			miss = _miss(event["observation"], ref, gaps)
		elif action == "verified":
			verified = ref
		elif action == "reopen":
			if verified:
				reopened.append(dict(ref, verified=verified))
			verified = None
		elif action == "reject":
			miss = verified = None
			reopened.clear()
	return miss, reopened


def _references(item, events, gaps):
	key = item["id"]
	miss, reopened = _trace(key, events, gaps)
	if item.get("source") == "漏检" and not miss:
		gaps.append(f"{key} 无可追溯的漏检登记")
	if item.get("source") == "复发" and not reopened:
		gaps.append(f"{key} 缺少验证关闭后重开的事件链")
	if miss:
		yield "漏检", miss
	for ref in reopened:
		yield "复发", ref


def _groups(history, gaps):
	events = _events(history, gaps)
	groups = defaultdict(list)
	for item in identified(history[-1]):
		if item["id"] not in events or item["state"] == "rejected" or item["level"] not in DEFECT:
			continue
		for kind, ref in _references(item, events[item["id"]], gaps):
			groups[kind, item["node"], item["trigger"]].append(
				dict(ref, requirement=item["requirement"], cause=item["cause"]))
	return groups


def patterns(history):
	require(history, "无历史记录")
	gaps = []
	groups = _groups(history, gaps)
	totals = {"漏检": 0, "复发": 0}
	suggestions = []
	for (kind, node, trigger), refs in sorted(groups.items()):
		totals[kind] += len(refs)
		check = "首审增加反例" if kind == "漏检" else "回归重放原反例"
		suggestions.append(dict(kind=kind, node=node, trigger=trigger, events=refs,
								count=len(refs), checkpoint=f"{check}：在 {node} 触发 {trigger}，逐项核对关联需求"))
	view = dict(missed=totals["漏检"], recurrences=totals["复发"], suggestions=suggestions,
				gaps=list(dict.fromkeys(gaps)),
				notice="仅据本功能可追溯事件提供候选检查点，未经确认不改规则。计数不能推算漏检率。")
	if gaps:
		view.update(recurrences=None, complete=False)
		view["notice"] += "历史有缺口，missed 仅为已证实的漏检数，漏检及复发总数未知。"
	return view
