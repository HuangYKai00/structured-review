"""只读投影，缺失字段不重算原判。"""
import json

from history_events import issues as history_issues
from report import render
from retrospective import missing_fields
from snapshot import require
from verdict import issue_effect, required_ids

STATES = ("open", "verifying", "closed", "accepted", "deferred", "rejected")


def pick(row, fields):
	return {key: row[key] for key in fields.split() if key in row}


def header(row):
	info = pick(row, "revision phase standalone_acceptance verdict stop")
	if isinstance(row.get("regression"), dict):
		info["regression"] = pick(row["regression"], "required executed failed pending regressed repaired recheck")
	return info


def effects(row):
	required = required_ids(row["checks"])
	return {i["id"]: issue_effect(i, required) for i in row["issues"]}


def needs_verification(item, by_id):
	return (item["state"] == "verifying" or by_id[item["id"]] == "pending"
			or (item["state"] == "open" and item["level"] == "R"))


def conditions(row):
	by_id, checks = effects(row), row["checks"]
	return dict(no_required_checks=not any(c["required"] for c in checks),
				failed_checks=[c["id"] for c in checks if c["result"] == "fail"],
				pending_checks=[c["id"] for c in checks if c["result"] == "pending"],
				blocking_issues=[k for k, v in by_id.items() if v == "blocking"],
				pending_issues=[i["id"] for i in row["issues"] if needs_verification(i, by_id)])


def summary(row):
	return dict(header(row), **pick(row, "scope basis missing_input counts stats"),
				changed_paths=len(row["changes"]), **conditions(row))


def brief(item, by_id):
	info = pick(item, "id level grade title state source check_ids requirement node trigger cause")
	return dict(info, effect=by_id[item["id"]])


def pending(row):
	by_id = effects(row)
	checks = [c for c in row["checks"] if c["result"] in ("fail", "pending")]
	items = [brief(i, by_id) for i in row["issues"]
			 if by_id[i["id"]] == "blocking" or needs_verification(i, by_id)]
	return dict(header(row), checks=checks, issues=items, missing_input=row["missing_input"],
				no_required_checks=not required_ids(row["checks"]))


def changes(row):
	revision = row["revision"]
	affected = [i["id"] for i in row["issues"] if any(h["round"] == revision for h in i["history"])]
	return dict(header(row), **pick(row, "changes counts"), baseline=revision == 1,
				**pick(row["request"], "basis_change impact_scope"), issue_ids=affected)


def issues(row, filters):
	by_id = effects(row)
	def matches(item):
		return all(v in item.get("check_ids", []) if k == "check" else item.get(k) == v
				   for k, v in filters.items())

	selected = [brief(i, by_id) for i in row["issues"] if matches(i)]
	return dict(header(row), matched=len(selected), issues=selected)


def _issue(row, args, gaps):
	require(len(args.inputs) == 1, "请提供一个问题编号")
	for item in history_issues(row):
		if isinstance(item, dict) and item.get("id") == args.inputs[0]:
			out = dict(header(row), issue=item)
			if gaps:
				out["unavailable"] = gaps
			return out
	raise ValueError("历史不完整，无法定位问题编号" if gaps else "未知问题编号")


def _sparse_view(row, action, gaps):
	if action == "report":
		original = json.dumps(row, ensure_ascii=False, indent=2).replace("\n", "\n    ")
		return "# 旧台账（保留原裁决）\n\n缺少字段或存在冲突，仅展示原始记录：" + "、".join(gaps) + "\n\n    " + original
	return dict(header(row), unavailable=gaps, warning="旧台账字段缺失或冲突，仅列原始身份与裁决，详见 show",
				identities=[pick(i, "id level state") for i in history_issues(row) if isinstance(i, dict)])


def query(row, args, gaps=None):
	action = args.action
	require(row, "无历史记录")
	if action == "issue":
		return _issue(row, args, gaps)
	require(not args.inputs, "多余的查询参数")
	if gaps:
		return _sparse_view(row, action, gaps)
	if action == "issues":
		return issues(row, args.filters)
	if action == "show":
		return row
	return {"summary": summary, "changes": changes, "pending": pending}[action](row)


def read_latest(prev, args, conflicts=None):
	gaps = missing_fields(prev) if prev and args.action != "show" else []
	gaps.extend(conflicts or [])
	if not gaps and args.action == "report":
		require(not args.inputs and prev, "无历史记录或参数不正确")
		return render(prev, blocking=getattr(args, "blocking", False))
	return query(prev, args, gaps)
