"""共用裁决优先级及各条件对结论的影响。旧记录只读取原判定。"""
DEFECT = {"P0", "P1", "P2", "P3"}
BLOCK = {"P0", "P1"}


def issue_effect(item, required):
	if item["state"] in ("closed", "rejected"):
		return None
	if item["level"] == "R":
		linked = required.intersection(item.get("check_ids", []))
		return "pending" if item.get("blocking") or linked else None
	if item["level"] not in DEFECT:
		return None
	if item["level"] in BLOCK or item["blocking"]:
		return "blocking"
	return "conditional" if item["state"] in ("deferred", "accepted") else "pending"


def _unblocked_verdict(checks, effects, incomplete):
	if incomplete or "pending" in effects or any(c["required"] and c["result"] != "pass" for c in checks):
		return "待验证"
	if "conditional" in effects or any(c["result"] in ("fail", "pending") for c in checks):
		return "有条件通过"
	return "通过"


def required_ids(checks):
	return {c["id"] for c in checks if c["required"]}


def verdict(checks, issues, missing, *, regression=None):
	if regression:
		if regression["failed"]:
			return "不通过"
		missing = missing or bool(regression["pending"])
	required = required_ids(checks)
	effects = {issue_effect(i, required) for i in issues}
	# 已确认的阻塞或必要项失败优先于缺少材料。
	if "blocking" in effects or any(c["required"] and c["result"] == "fail" for c in checks):
		return "不通过"
	return _unblocked_verdict(checks, effects, missing or not required)
