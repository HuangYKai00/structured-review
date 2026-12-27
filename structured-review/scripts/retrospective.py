"""旧账分列续写条件、可读问题和可信计数。"""
from collections import Counter, namedtuple

from history_events import history_conflicts, issue_gaps, issues, round_events, strings
from round_checks import PHASES, check_matrix, nonempty
from verdict import DEFECT


RoundAudit = namedtuple("RoundAudit", "append_gaps stat_gaps readable counts")


def _stop_ok(row):
	stop, request = row.get("stop"), row.get("request")
	if stop != []:
		return strings(stop)
	if row.get("phase") == "acceptance" or (isinstance(request, dict) and request.get("first_only")):
		return False
	return not any(type(i.get("failures")) is int and i["failures"] >= 2
				   for i in issues(row) if isinstance(i, dict))


def _snapshot_ok(snap):
	return (isinstance(snap, dict) and strings(snap.get("paths")) and bool(snap["paths"])
			and isinstance(snap.get("files"), dict) and nonempty(snap.get("token")))


def _links_ok(links):
	return isinstance(links, list) and all(strings(p) and len(p) == 2 for p in links)


def _required(row):
	gaps = [key for key in ("scope", "basis", "verdict") if not nonempty(row.get(key))]
	revision = row.get("revision")
	if type(revision) is not int or revision < 1:
		gaps.append("revision")
		revision = 0
	if row.get("phase") not in PHASES:
		gaps.append("phase")
	if not _stop_ok(row):
		gaps.append("stop")
	if not _links_ok(row.get("links")):
		gaps.append("links")
	if not _snapshot_ok(row.get("snapshot")):
		gaps.append("snapshot")
	try:
		check_matrix(row.get("checks"), archived=True)
	except (ValueError, TypeError):
		gaps.append("checks")
	return gaps, revision


def _issue_fields(row, revision):
	if not isinstance(row.get("issues"), list):
		return ["issues"], [], Counter()
	gaps, readable, totals = [], [], Counter()
	names, roots = set(), set()
	for index, item in enumerate(row["issues"]):
		path = f"issues[{index}]"
		errors = issue_gaps(item, revision, totals)
		if errors:
			gaps.extend(f"{path}.{field}" for field in errors)
			continue
		key, root = item["id"], item["fingerprint"]
		if key in names or root in roots:
			gaps.append(path + ".id/fingerprint")
		else:
			readable.append(item)
		names.add(key)
		roots.add(root)
	return gaps, readable, totals


def _counts_ok(counts):
	return isinstance(counts, dict) and all(type(n) is int and n >= 0 for n in counts.values())


def _metrics(row, totals):
	gaps = [key for key in ("stats", "request") if not isinstance(row.get(key), dict)]
	if not strings(row.get("changes")):
		gaps.append("changes")
	if type(row.get("missing_input")) is not bool:
		gaps.append("missing_input")
	counts = row.get("counts")
	if not _counts_ok(counts):
		return gaps + ["counts"], {}
	# 计数器可省略零值。事件核对不符时，仅让该类计数失效。
	known = {}
	for key in ("复发", "重复"):
		if counts.get(key, 0) == totals[key]:
			known[key] = totals[key]
		else:
			gaps.append("counts." + key)
	return gaps, known


def audit_round(row, statistics=True):
	if not isinstance(row, dict):
		return RoundAudit(["row"], [], [], {})
	required, revision = _required(row)
	gaps, readable, totals = _issue_fields(row, revision)
	extra, known = _metrics(row, totals) if statistics else ([], {})
	return RoundAudit(required + gaps, extra, readable, {} if gaps else known)


def missing_fields(row, critical=False):
	audit = audit_round(row, statistics=not critical)
	return audit.append_gaps + audit.stat_gaps


def observe(issue, revision, previous, origins, changes):
	events = [e for _, e in round_events(issue, revision)]
	first = events[0].get("observation", {}) if events else {}
	if previous is None and first.get("level") in DEFECT:
		origins[first["source"]] += 1
	level = previous or first.get("level")
	for event in events:
		if event.get("action") == "reclassify":
			new = event["finding"]["level"]
			changes.append(dict(id=issue["id"], before=level, after=new, reason=event["reason"]))
			level = new
	if level and level != issue["level"]:
		changes.append(dict(id=issue["id"], before=level, after=issue["level"], reason="缺重分类事件"))
	return issue["level"]


def retrospective(history):
	result, levels, previous = [], {}, {}
	origins, totals = Counter(), {"重复": 0, "复发": 0}
	for row in history:
		audit = audit_round(row)
		row = row if isinstance(row, dict) else {}
		conflicts = history_conflicts(previous, row)
		revision, changes = row.get("revision"), []
		for issue in audit.readable:
			key = issue["id"]
			levels[key] = observe(issue, revision, levels.get(key), origins, changes)
		for key, value in totals.items():
			if conflicts or key not in audit.counts:
				totals[key] = None
			elif value is not None:
				totals[key] += audit.counts[key]
		result.append(dict(revision=revision, verdict=row.get("verdict", "未记录"),
						   missing=audit.append_gaps + audit.stat_gaps + conflicts,
						   level_changes=changes, stop=row.get("stop"), counts=row.get("counts")))
		previous = row
	return dict(rounds=result, first_defect_sources=dict(origins),
				repeated_observations=totals["重复"], recurrences=totals["复发"],
				false_positive_rate=None, miss_rate=None,
				note="按首次登记来源统计。复发按已关闭后重开，重复按追加观察。缺少独立标注时误报率、漏检率无数据。")
