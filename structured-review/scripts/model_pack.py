"""精简转换行共享需求，保留声明顺序和孤立状态。"""
from copy import deepcopy

from model_schema import EDGE, normalize
from snapshot import digest, require

COLUMNS = ("id", "from", "action", "to")
OPTIONS = EDGE.difference(COLUMNS)
EXTRA = OPTIONS - {"requirements"}


def _row(edge, requirements):
	row = [edge[k] for k in COLUMNS]
	extra = {k:v for k,v in edge.items() if k in EXTRA and v}
	if edge["requirements"] != requirements:
		# 显式空数组表示此边未映射，不能套用整图的需求。
		extra["requirements"] = edge["requirements"]
	if extra:
		row.append(extra)
	return row


def _pack(model):
	header = {k: model[k] for k in ("start", "states", "terminals", "initial", "requirements")}
	if model["modules"]:
		header["modules"] = model["modules"]
	rows = [_row(e, model["requirements"]) for e in model["edges"]]
	return dict(key=digest(model)[:16], **header, edges=rows)


def pack_model(model):
	return deepcopy(_pack(normalize(model)))


def _edge(row, requirements):
	require(isinstance(row, list) and len(row) in (4, 5), "精简转换须为四或五列")
	extra = row[4] if len(row) == 5 else {}
	require(isinstance(extra, dict) and extra.keys() <= OPTIONS, "精简转换属性无效")
	return {**dict(zip(COLUMNS, row)), "requirements": requirements, **extra}


def unpack_model(payload):
	"""重用完整模型校验，摘要及规范形式不符时须回到原始资料。"""
	require(isinstance(payload, dict) and isinstance(payload.get("edges"), list), "缺少精简模型")
	require(len(payload["edges"]) <= 8192, "单个模型最多 8192 条边")
	base = dict(payload, version=2)
	base.pop("key", None)
	base["edges"] = [_edge(r, base.get("requirements")) for r in payload["edges"]]
	model = normalize(base)
	require(_pack(model) == payload, "精简模型不完整或不匹配，请恢复完整模型")
	return deepcopy(model)
