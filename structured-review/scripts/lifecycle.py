"""按事件维护修复、裁决和停止条件。"""
from copy import deepcopy

from snapshot import require
from round_checks import ProofIndex, placeholder
from validate import check_blocking, fields, validate_finding, check_links, current_fields, evidence_key
from verdict import BLOCK, required_ids

ACTIONS = {
	"fixed": ({"open", "deferred", "accepted"}, "verifying"),
	"verified": ({"verifying"}, "closed"),
	"failed": ({"verifying"}, "open"),
	"defer": ({"open"}, "deferred"),
	"accept": ({"open"}, "accepted"),
	"reject": ({"open", "deferred", "accepted"}, "rejected"),
	"reopen": ({"closed", "rejected", "accepted", "deferred"}, "open"),
}
REPAIRS = {"fixed", "failed", "verified"}


def check_event(event, *, archived=False):
	"""轮次和观察仅由台账生成。"""
	fields(event, "id action evidence")
	action = event["action"]
	allowed = {"id", "action", "evidence"}
	if action in REPAIRS:
		allowed.add("attempt")
		if "attempt" in event:
			require(type(event["attempt"]) is int and event["attempt"] > 0, "attempt 须为正整数")
	elif action in {"accept", "defer", "reject"}:
		allowed.add("decision")
		fields(event, "decision")
	elif action == "reopen":
		allowed.update(("reason", "caused_by"))
		fields(event, "reason")
		if "caused_by" in event:
			fields(event, "caused_by")
	elif action == "reclassify":
		allowed.update(("reason", "finding"))
		fields(event, "reason")
		require(isinstance(event.get("finding"), dict), "重分类须提供 finding 对象")
	else:
		raise ValueError("未知事件动作")
	extra = event.keys() - allowed
	if archived:
		# 旧账保留业务附注，仅拒绝有歧义的字段。
		extra &= {"attempt", "decision", "reason", "caused_by", "finding", "observation"}
	require(not extra, f"{action} 不允许字段 {'、'.join(sorted(extra))}")
	if not archived:
		_check_proof(action, event["evidence"])
	return action


def _check_proof(action, text):
	if action in ("verified", "reclassify", "reopen"):
		require(not placeholder(text), "须提供可核对的具体证据")


def check_risk_change(item, new, checks):
	if new["level"] != "R" or new.get("blocking"):
		return
	# 同轮连续重分类也逐次核对。
	required = required_ids(checks.values())
	linked = item["level"] == "R" and required.intersection(item.get("check_ids", []))
	if item.get("blocking") or linked:
		require(required.intersection(new.get("check_ids", [])),
				"重分类丢失必要项关联，须关联必要条件或明确保留阻塞风险")


def reclassify(item, event, checks, phase, prior):
	new = event["finding"]
	require(validate_finding(new) == item["fingerprint"] and item["state"] == "open",
			"重新分类需同一开放问题")
	check_links(new, checks, phase, new=True)
	check_risk_change(item, new, checks)
	if item["level"] != new["level"] or item.get("blocking",False) != new.get("blocking",False):
		proof = evidence_key(event["evidence"])
		require(proof not in history_evidence(item["history"]) and proof not in _linked_proofs(item, prior),
				"改变级别或阻塞须新证据")
	keep = {k: item[k] for k in ("id", "state", "history", "first", "failures", "fingerprint")}
	item.clear()
	item.update(keep)
	item.update(current_fields(new))


def _linked_proofs(item, index):
	# 仅追溯本问题历次关联，含重分类前的旧号。
	links = set(item.get("check_ids", ()))
	for entry in item["history"]:
		for key in ("observation", "finding"):
			if key in entry:
				links.update(entry[key].get("check_ids", ()))
	return set().union(*(index.by_id.get(k, ()) for k in links))


def repair_event(item, event, *, failures=()):
	# 按 fixed 顺序计次，不依赖旧账的 attempt。
	history = item["history"]
	action = event["action"]
	attempt = sum(h.get("action") == "fixed" for h in history)
	if action == "fixed":
		attempt += 1
	else:
		require(attempt > 0, "缺少对应修复记录")
		proof = evidence_key(event["evidence"])
		# 失败可重复计数，关闭还须排除旧观察和关联证据。
		if action == "verified":
			used = set(history_evidence(history)).union(failures)
		else:
			used = {evidence_key(h["evidence"]) for h in history if h.get("action") in ("fixed","verified")}
		require(proof not in used, "需提供本次独立验证证据")
	if "attempt" in event:
		require(event["attempt"] == attempt, "修复轮次不匹配")
	return {**event, "attempt": attempt}


def history_evidence(history):
	# 重分类、问题和定级可引用不同材料。
	for entry in history:
		if "evidence" in entry:
			yield evidence_key(entry["evidence"])
		for key in ("observation", "finding"):
			if key in entry:
				finding = entry[key]
				yield from _finding_evidence(finding)
				if "severity_basis" in finding:
					yield from _finding_evidence(finding["severity_basis"])


def _finding_evidence(finding):
	yield evidence_key(finding["evidence"])
	proof = finding.get("reproduction")
	if isinstance(proof, dict) and isinstance(proof.get("result"), str):
		yield evidence_key(proof["result"])


def reopen(item, event, phase, by_id, links, counts, stop, failures=()):
	require(phase == "initial" or item["level"] not in ("S", "N"),
			"首审之外不能重开建议或额外需求")
	proof = evidence_key(event["evidence"])
	require(proof not in failures and proof not in history_evidence(item["history"]), "重新打开需要新证据")
	if item["state"] != "closed":
		require("caused_by" not in event, "仅关闭后复发可指定 caused_by")
		return
	other = event.get("caused_by")
	if other is not None:
		require(other in by_id and other != item["id"], "无效的关联问题")
		if [item["id"], other] in links:
			stop.append("修复相互破坏")
		links.append([other, item["id"]])
	counts["复发"] += 1


def transition(item, event, stop, *, checks=None, failures=()):
	action = event["action"]
	require(action in ACTIONS and item["state"] in ACTIONS[action][0], "非法状态转换")
	if action in REPAIRS:
		event = repair_event(item, event, failures=failures)
	if action in {"accept", "defer"}:
		if checks is not None and item["level"] in ("P2", "P3"):
			check_blocking(item, checks)
		require(item["level"] not in BLOCK and not item.get("blocking"), "不能延期阻塞项")
	if action == "failed":
		item["failures"] += 1
		if item["failures"] >= 2:
			stop.append(item["id"] + " 两次修复失败")
	if action == "verified":
		item["failures"] = 0
	item["state"] = ACTIONS[action][1]
	return event


def _incomplete(checks):
	return ProofIndex({"checks": [c for c in checks.values() if c["result"] != "pass"]})


def apply_events(prev, req, issues, counts, *, earlier_failures=None):
	phase = req["phase"]
	by_id = {i["id"]: i for i in issues}
	checks = {c["id"]: c for c in req["checks"]}
	links = [] if not prev or phase == "initial" else deepcopy(prev["links"])
	prior = earlier_failures or ProofIndex(prev)
	current = _incomplete(checks)
	stop = []
	for event in req.get("events", []):
		require(not stop, "已触发停止条件，请仅记录截至停止点的事件")
		action = check_event(event)
		item = by_id.get(event["id"])
		require(item is not None, "未知问题编号")
		if action == "reclassify":
			reclassify(item, event, checks, phase, prior)
		else:
			failures = _linked_proofs(item, prior)
			# 当轮失败能证明复发，不能证明修复成功。
			if action == "verified":
				failures.update(_linked_proofs(item, current))
			if action == "reopen":
				reopen(item, event, phase, by_id, links, counts, stop, failures)
			event = transition(item, event, stop, checks=checks, failures=failures)
		item["history"].append({**event, "round": req["revision"] + 1})
		counts[action] += 1
	return links, _stop(req, stop)


def _stop(req, stop):
	if req["phase"] == "acceptance":
		stop.append("验收结束")
	if req.get("first_only") is True:
		stop.append("用户限定首轮")
	return stop
