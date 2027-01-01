"""仅协调单轮台账计算。传入的历史记录保持原样。"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone

from lifecycle import apply_events
from regression_gate import regression_gate, bind_issues
from round_checks import placeholder
from snapshot import require, diff
from validate import (check_round, check_reuse, check_links, current_fields,
					  fingerprint, validate_finding)
from verdict import DEFECT, issue_effect, required_ids, verdict


def merge_observation(item, f):
	require(f["level"] == item["level"] and
			(f["level"] in ("S", "N") or f.get("blocking", False) == item.get("blocking", False)),
			"级别变化请用 reclassify 事件并附证据")
	if item["state"] in ("closed", "accepted", "deferred", "rejected"):
		raise ValueError("历史裁决不可隐式覆盖，实质新证据请用 reopen")
	if f.get("check_ids"):
		item["check_ids"] = list(dict.fromkeys(item.get("check_ids", []) + f["check_ids"]))


def merge_findings(prev, req, counts):
	checks = {c["id"]: c for c in req["checks"]}
	revision = req["revision"] + 1
	issues = deepcopy(prev.get("issues", []))
	index = {i["fingerprint"]: i for i in issues}
	require(len(index) == len({i["id"] for i in issues}) == len(issues), "台账编号或指纹重复")
	if req["phase"] == "initial":
		for item in issues:
			item["failures"] = 0
	for f in req.get("findings", []):
		key = validate_finding(f)
		item = index.get(key)
		check_links(f, checks, req["phase"], new=item is None)
		if item:
			merge_observation(item, f)
			counts["重复"] += 1
		else:
			item = {**current_fields(f), "id": f"F-{len(issues)+1:03d}", "state": "open", "failures": 0,
					"fingerprint": key, "history": [], "first": revision}
			issues.append(item)
			index[key] = item
			counts["新增缺陷" if f["level"] in DEFECT else f["level"]] += 1
			counts["来源-" + f["source"]] += 1
		item["history"].append({"round": revision, "observation": f})
	return issues


def statistics(checks, issues):
	return {"覆盖项": len(checks), "检查结果": dict(Counter(c["result"] for c in checks)),
			"问题总数": len(issues), "分级": dict(Counter(i["level"] for i in issues)),
			"状态": dict(Counter(i["state"] for i in issues))}


def check_risk_links(prev, req, issues):
	"""按前后实际风险关联核验，改号和重分类都不能代替风险处置。"""
	old, current = required_ids(prev["checks"]), required_ids(req["checks"])
	linked = {i["id"] for i in prev["issues"] if i["level"] == "R" and old.intersection(i.get("check_ids", []))}
	for item in issues:
		if item["id"] not in linked or item["level"] != "R" or item["state"] in ("closed", "rejected"):
			continue
		require(issue_effect(item, current), item["id"] + " 重审丢失必要项风险关联，请保留阻塞、关联必要项或明确处置")


def _new_static(c, prev):
	return ("observed" not in c and c["result"] in ("pass","fail")
			and c not in prev.get("checks", ()))


def _acceptance(req, prev):
	if not prev:
		changes = [e["finding"] for e in req.get("events", ()) if e["action"] == "reclassify"]
		for f in req.get("findings", []) + changes:
			require(f["source"] == "首轮", "独立验收来源须为首轮")
	for c in req["checks"]:
		if c["result"] in ("pass","fail"):
			require(not placeholder(c["evidence"]), "验收需具体结果，否则标 pending")
			if c.get("observed","static") != "static":
				require(not placeholder(c.get("environment","")), "实测验收需环境，否则标 pending")


def _matrix(req, prev):
	if req["phase"] == "acceptance":
		_acceptance(req, prev)
	return [dict(c, observed="static") if _new_static(c, prev)
			else c for c in req["checks"]]


def advance(prev, req, snap, *, earlier_failures=None):
	check_round(req, prev)
	require(req["token"] == snap["token"], "审查输入已变化，请重新核实")
	check_reuse(req, prev, snap, earlier_failures)
	revision = req["revision"] + 1
	counts = Counter()
	issues = merge_findings(prev, req, counts)
	links, stop = apply_events(prev, req, issues, counts, earlier_failures=earlier_failures)
	if prev:
		check_risk_links(prev, req, issues)
	missing = "missing" in snap["files"].values() or not any(
		len(v) == 64 for v in snap["files"].values())
	regression = regression_gate(req, snap["token"], prev.get("regression"))
	bind_issues(req, prev.get("regression", {}), regression, issues)
	conclusion = verdict(req["checks"], issues, missing, regression=regression)
	stats = statistics(req["checks"], issues)
	return {**({"regression":regression} if regression else {}),
			"revision": revision, "time": datetime.now(timezone.utc).isoformat(), "stats": stats,
			"standalone_acceptance": not prev and req["phase"] == "acceptance",
			"scope": req["scope"], "basis": req["basis"], "phase": req["phase"],
			"checks": _matrix(req, prev), "snapshot": snap, "changes": diff(prev.get("snapshot", {}), snap),
			"issues": issues, "counts": dict(counts), "links": links, "stop": stop,
			"verdict": conclusion, "missing_input": missing, "request": req}
