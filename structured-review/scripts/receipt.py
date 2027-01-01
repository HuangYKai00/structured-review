"""从已验链的记录生成短回执，保留完整存档。"""
from history_events import issues
from queries import conditions, header, pick
from retrospective import audit_round, history_conflicts
from snapshot import require


def _rows(row, field):
	entries = row.get(field)
	if not isinstance(entries, list):
		return {}
	return {c["id"]: c for c in entries if isinstance(c, dict) and isinstance(c.get("id"), str)}


def _signals(row, valid):
	checks = [c for c in _rows(row, "checks").values() if "required" in c and "result" in c]
	data = conditions({"checks": checks, "issues": valid})
	data["missing_input"] = row.get("missing_input")
	data["required_failures"] = [c["id"] for c in checks if c["required"] and c["result"] == "fail"]
	data["issue_ids"] = list(_rows(row, "issues"))
	if _incomplete(row.get("checks"),checks,True):
		if data["no_required_checks"]:
			data["no_required_checks"] = None
		_unknown(data, "required_failures failed_checks pending_checks")
	if _incomplete(row.get("issues"),valid):
		_unknown(data, "issue_ids blocking_issues pending_issues")
	return data


def _incomplete(raw, valid, required=False):
	return not isinstance(raw,list) or len(raw)!=len(valid) or required and not valid


def _unknown(data, fields):
	for key in fields.split():
		if not data[key]:
			data[key] = None


def _changed(prev, row, field, key):
	# 结论不变也比较证据和事件。
	before, after = _rows(prev, field), _rows(row, field)
	return {k: after.get(k, {}).get(key) for k in sorted(before.keys() | after.keys())
			if before.get(k) != after.get(k)}


def _delta(prev, row, valid):
	data = pick(row, "revision phase changes stop missing_input")
	data.update(pick(header(row), "regression"))
	data.update(checks=_changed(prev, row, "checks", "result"),
				issues=_changed(prev, row, "issues", "state"),
				original_verdict=row.get("verdict"))
	data.update(pick(_signals(row, valid), "blocking_issues pending_issues required_failures"))
	for key in ("basis", "scope"):
		if row.get(key) != prev.get(key):
			data[key] = row.get(key)
	return data


class Receipt:
	"""流式比对，仅保留上轮和返回字段。"""
	def __init__(self, case, since=None):
		self.case = case
		self.last = {}
		self.gaps = {}
		self.conflicts = {}
		self.valid = []
		self.since = since
		self.delta = []

	def append(self, row):
		revision = str(row["revision"])
		audit = audit_round(row)
		self.valid = audit.readable
		if audit.append_gaps or audit.stat_gaps:
			self.gaps[revision] = audit.append_gaps + audit.stat_gaps
		errors = history_conflicts(self.last, row)
		if errors:
			self.conflicts[revision] = errors
		if self.since is not None and row["revision"] > self.since:
			self.delta.append(_delta(self.last, row, self.valid))
		self.last = row
		return audit.append_gaps + errors, audit.stat_gaps

	def view(self, recorded):
		row = self.last
		require(row, "无历史记录")
		data = dict(header(row), case=self.case, recorded=recorded)
		data.update(_signals(row, self.valid))
		if self.since is not None:
			require(0 <= self.since <= row["revision"], "起始轮次超出已记录范围")
			data.update(since=self.since, delta=self.delta)
		if self.gaps or self.conflicts:
			data.update(original_verdict=row.get("verdict"), verdict=None,
						stop=row.get("stop"), unavailable=self.gaps, conflicts=self.conflicts)
			if str(row["revision"]) not in self.gaps.keys() | self.conflicts.keys():
				data["history_only"] = True
			if len(self.valid) != len(issues(row)):
				data["identities"] = [pick(i, "id level state blocking") for i in issues(row)
									  if isinstance(i, dict)]
		return data
