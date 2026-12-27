"""按边号还原计划。摘要不证明执行。"""
from copy import deepcopy

from model_pack import unpack_model
from path_result import REASONS, _describe, _limits, details, plan
from snapshot import digest, require

DEFAULTS = _limits(12, 32, 1000)


def _extras(rows):
	return dict(assumptions={p["id"]: p["assumptions"] for p in rows if p["assumptions"]},
				partial_end={p["id"]: p["end"] for p in rows if not p["terminal"]},
				failures=list(dict.fromkeys(e for p in rows for e in p["failures"])))


def pack_paths(model, result):
	require(isinstance(model, dict) and "edges" in model, "缺少模型字典")
	rows, stats = result["paths"], result["summary"]
	require(stats["executed"] is False, "仅压缩未执行的计划")
	out = dict(model=digest(model)[:16], executed=False, paths=[p["edges"] for p in rows],
			   variants=[stats["covered_variants"], stats["reachable_variants"]])
	gaps = {e["id"]: e["code"] for e in result["uncovered"]}
	extras = dict(_extras(rows), uncovered=gaps, stopped=result["stopped"],
				  uncovered_requirements=stats["uncovered_requirements"])
	out.update((key, value) for key, value in extras.items() if value)
	out.update(details(result))
	if result["limits"] != DEFAULTS:
		out["limits"] = result["limits"]
	if stats["total_edges"] != len(model["edges"]):
		targets = set(result["covered"]).union(gaps)
		out["focus"] = [e["id"] for e in model["edges"] if e["id"] in targets]
	return deepcopy(dict(out, check=digest(result)[:16]))


def replay(model, chain):
	require(0 < len(chain) <= 128, "请传 1 至 128 个边号")
	edges = {e["id"]:e for e in model["edges"]}
	require(all(k in edges for k in chain), "未知边号")
	return _describe(model, chain, lookup=edges)


def _paths(model, packet, limits, indices):
	paths = packet["paths"]
	require(isinstance(paths, list) and len(paths) <= limits["max_paths"], "路径数量异常")
	for n, chain in enumerate(paths, 1):
		require(isinstance(chain, list) and 0 < len(chain) <= limits["max_steps"], "路径步数异常")
		yield _describe(model, chain, n, indices)


def _coverage(indices, rows, packet):
	gaps = packet.get("uncovered", {})
	targets = set(packet.get("focus", indices))
	seen = {k for p in rows for k in p["edges"]}
	covered = [k for k in indices if k in targets and k in seen]
	require(targets == set(covered).union(gaps) and seen.isdisjoint(gaps), "覆盖记录冲突")
	missing = [dict(id=k, code=gaps[k], reason=REASONS[gaps[k]]) for k in indices if k in gaps]
	return covered, missing


def _restore(model, packet):
	limits = _limits(**packet.get("limits", DEFAULTS))
	indices = {e["id"]:e for e in model["edges"]}
	rows = list(_paths(model, packet, limits, indices))
	covered, missing = _coverage(indices, rows, packet)
	count, total = packet["variants"]
	require(type(count) is int and type(total) is int and len(covered) <= count <= total, "变体计数异常")
	return details(packet) | plan(model, limits, rows, covered, missing, packet.get("stopped",[]), count, total)


def unpack_paths(model, payload):
	try:
		require(payload["model"] == digest(model)[:16], "模型字典不匹配，请获取完整输出")
		if "dictionary" in payload:
			payload = payload.copy()
			require(unpack_model(payload.pop("dictionary")) == model, "附带字典与当前模型不一致")
		result = _restore(model, payload)
		require(digest(pack_paths(model, result)) == digest(payload), "路径摘要或字段不一致")
		return deepcopy(result)
	except (TypeError, KeyError, AttributeError, IndexError) as error:
		raise ValueError("模型或路径包不完整") from error
