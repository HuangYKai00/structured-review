"""校验状态、转换和依赖。显式表、精简包和受控原文共用。"""
from snapshot import require

FIELDS = {"version", "start", "states", "terminals", "initial", "requirements", "modules", "edges"}
EDGE = {"id", "from", "to", "action", "guard", "set", "requirements", "modules", "failure", "evidence"}


def name(value, field, allowed=None):
	require(isinstance(value, str) and value.strip() == value and value and value.isprintable(),
			f"{field} 须为无首尾空白的可见文本")
	require(allowed is None or value in allowed, f"{field} 引用未声明的 {value}")
	return value


def names(values, field, allowed=None):
	require(isinstance(values, list), f"{field} 须为数组")
	for value in values:
		name(value, field, allowed)
	require(len(values) == len(set(values)), f"{field} 重复")
	return values


def flags(values, field, initial=None):
	require(isinstance(values, dict), f"{field} 须为对象")
	for key, value in values.items():
		name(key, field, initial)
		require(type(value) is bool or (initial is None and value is None), f"{field}.{key} 非布尔值")
	return values


def dependencies(modules):
	require(isinstance(modules, dict), "modules 须为对象")
	require(len(modules) <= 512, "单个模型最多 512 个模块")
	for key, refs in modules.items():
		name(key, "模块")
		if refs is not None:
			names(refs, f"模块 {key} 的依赖", modules)
	return modules


def transition(edge, index, model, legacy):
	key = f"第 {index} 条边"
	require(isinstance(edge, dict), key + " 须为对象")
	fields = {"from", "to", "action", "evidence", "failure"} if legacy else EDGE
	extra = edge.keys() - fields
	require(not extra, f"{key} 未知字段 {sorted(extra)}")
	code = f"E{index:03d}" if legacy else name(edge.get("id"), key + " id")
	for attr in ("from", "to"):
		name(edge.get(attr), f"{code} {attr}", model["states"])
	require(edge["from"] not in model["terminals"], f"{code} 从已声明终点出发")
	name(edge.get("action"), code + " action")
	out = {"id": code, "failure": False, "evidence": "", **edge}
	require(type(out["failure"]) is bool, code + " failure 非布尔值")
	require(isinstance(out["evidence"], str), code + " evidence 非文本")
	for field in ("guard", "set"):
		out[field] = flags(edge.get(field, {}), f"{code} {field}", model["initial"])
	for field in ("requirements", "modules"):
		out[field] = names(edge.get(field, []), f"{code} {field}", model[field])
	return out


def normalize(raw):
	require(isinstance(raw, dict), "模型须为对象")
	legacy = raw.keys() == {"start", "states", "edges"}
	if not legacy:
		require(type(raw.get("version")) is int and raw["version"] == 2, "需要 version=2 或 V1.1 流程图")
		extra = raw.keys() - FIELDS
		require(not extra, f"模型未知字段 {sorted(extra)}")
		require("terminals" in raw and "requirements" in raw, "须声明 terminals 和 requirements")
	states = names(raw.get("states"), "states")
	require(len(states) <= 4096, "单个模型最多 4096 个状态")
	require(raw.get("start") in states, "入口 start 未声明")
	edges = raw.get("edges")
	require(isinstance(edges, list), "edges 须为数组")
	require(len(edges) <= 8192, "单个模型最多 8192 条边")
	model = dict(version=2, start=raw["start"], states=states,
				 terminals=names(raw.get("terminals", []), "terminals", states),
				 requirements=names(raw.get("requirements", []), "requirements"),
				 initial=flags(raw.get("initial", {}), "initial"),
				 modules=dependencies(raw.get("modules", {})))
	require(len(model["initial"]) <= 256, "单个模型最多 256 个布尔变量")
	model["edges"] = [transition(e, n, model, legacy) for n, e in enumerate(edges, 1)]
	names([e["id"] for e in model["edges"]], "边 ID")
	return model
