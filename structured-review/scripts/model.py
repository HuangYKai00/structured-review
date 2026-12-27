"""解析转换表或旧流程图。"""
import re

from snapshot import parse_input, require, unique
from model_schema import FIELDS, EDGE, name, names, flags, dependencies, transition, normalize
from model_pack import unpack_model


def parts(value):
	return [] if value in ("", "-") else [s.strip() for s in re.split("[，,]", value)]


def assignment(value, allow_unknown=False):
	values = {"true": True, "false": False}
	if allow_unknown:
		values["?"] = None
	pairs = []
	for clause in parts(value):
		key, _, literal = map(str.strip, clause.partition("="))
		require(literal in values, f"只支持布尔赋值，收到 {clause}")
		pairs.append((key, values[literal]))
	return unique(pairs)


def columns(line):
	return [s.strip() for s in line.removeprefix("|").removesuffix("|").split("|")]


def _required(value, field, number):
	# 空值标记不能充当状态、动作或边号。
	require(value not in ("", "-"), f"第 {number} 行{field}必填，不能留空或填 -")


def table_edge(row, i, number):
	row = {"编号": f"E{i:03d}", **row}
	for field in ("编号", "起点", "动作", "到达"):
		_required(row[field], field, number)
	failed = row.get("失败", "")
	require(failed in ("", "-", "否", "是"), "失败列须填是或否")
	proof = row.get("证据", "")
	return {"id": row["编号"], "from": row["起点"], "action": row["动作"], "to": row["到达"],
			"requirements": parts(row["需求"]), "failure": failed == "是",
			"guard": assignment(row.get("守卫", "")), "set": assignment(row.get("写入", "")),
			"modules": parts(row.get("模块", "")), "evidence": "" if proof == "-" else proof}


def _table_lines(text):
	# 跳过标题，保留 # 开头的边号。
	for number, raw in enumerate(text.splitlines(), 1):
		line = raw.strip()
		if line and ("|" in line or not re.match(r"^#{1,6}\s", line)):
			yield number, line


def _read_rows(lines):
	meta, edges = {}, []
	lines = iter(lines)
	for number, line in lines:
		if "|" in line:
			break
		key, *values = re.split("[:：]", line, maxsplit=1)
		require(values and key in {"入口","终点","初值","需求","模块","状态"}, f"第 {number} 行不是模型声明")
		require(key not in meta, f"重复声明 {key}")
		meta[key] = values[0].strip()
		if key == "入口":
			_required(meta[key], key, number)
	else:
		return meta, edges
	fields = {"起点","动作","到达","需求"}
	header = names(columns(line), "表头", fields | {"守卫","写入","模块","证据","失败","编号"})
	require(fields <= set(header), "转换表至少需要起点、动作、到达、需求")
	for number, line in lines:
		cells = columns(line)
		require(len(cells) == len(header), f"第 {number} 行列数不一致，请核对{'、'.join(header)}")
		if not edges and all(re.fullmatch(":?-+:?", s) for s in cells):
			continue
		edges.append(table_edge(dict(zip(header, cells)), len(edges)+1, number))
	return meta, edges


def table(text):
	meta, edges = _read_rows(_table_lines(text))
	require(edges and {"入口", "终点", "需求"} <= meta.keys(), "须提供入口、终点、需求和至少一条转换")
	inferred = list(dict.fromkeys(s for e in edges for s in (e["from"], e["to"])))
	modules = parse_input(meta.get("模块", "{}"))
	return dict(version=2, start=meta["入口"], terminals=parts(meta["终点"]), edges=edges, modules=modules,
				states=parts(meta["状态"]) if "状态" in meta else inferred,
				initial=assignment(meta.get("初值", ""), True), requirements=parts(meta["需求"]))


def parse_model(text, *, diagram=False):
	text = text.lstrip("\ufeff")
	raw = parse_input(text.strip()) if text.lstrip().startswith(("{", "[")) else table(text)
	if diagram and isinstance(raw, dict) and raw.keys() == {"start", "states", "edges"}:
		return raw
	model = unpack_model(raw) if isinstance(raw, dict) and "key" in raw else normalize(raw)
	return graph_view(model) if diagram else model


def missing_mappings(model):
	by_edge = [e["id"] for e in model["edges"] if not e["requirements"]]
	linked = {r for e in model["edges"] for r in e["requirements"]}
	return {"edges_without_requirements": by_edge,
			"unmapped_requirements": [r for r in model["requirements"] if r not in linked],
			"declared_terminals": bool(model["terminals"])}


def graph_view(model):
	"""旧图仅表连通，不判守卫。"""
	edges = []
	for item in model["edges"]:
		label = [item["id"], item["action"], *item["requirements"]]
		for field, title in (("guard", "需"), ("set", "写")):
			if item[field]:
				label.append(title + " " + ", ".join(f"{k}={str(v).lower()}" for k,v in item[field].items()))
		edges.append({k:item[k] for k in ("from","to","failure","evidence")} | {"action":" · ".join(label)})
	return dict(start=model["start"], states=model["states"], edges=edges)
