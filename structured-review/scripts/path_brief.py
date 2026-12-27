"""复用同版模型和路径包校验。"""
from model import missing_mappings
from model_pack import pack_model
from path_pack import DEFAULTS, pack_paths, unpack_paths
from paths import compact_paths
from snapshot import digest, require
from source_model import source_sheet, expand_source, parse_source


def path_view(model, result, args, text=None):
	"""字典错配时返回全量。"""
	key = args.known_model
	if key is None or key == digest(model)[:16]:
		if getattr(args, "brief", False):
			packet = brief_paths(model, result)
			if getattr(args,"sheet",False) and key is None:
				packet["source"] = source_sheet(text)
			return packet
		if args.packed:
			packed = pack_paths(model, result)
			return dict(packed, dictionary=pack_model(model)) if key is None else packed
	output = compact_paths(result) if args.compact else dict(result, model=model)
	return dict(output, mapping=missing_mappings(model))


def brief_paths(model, result):
	packet = pack_paths(model, result)
	# 多字符编号保留数组，避免歧义。
	packet["paths"] = ["".join(row) if all(len(k) == 1 for k in row) else row
					   for row in packet["paths"]]
	if "limits" in packet:
		packet["limits"] = {k: v for k, v in packet["limits"].items() if v != DEFAULTS[k]}
	return packet


def restore_brief(model, payload):
	"""直接复算短包，拒绝冗余及错配。"""
	require(isinstance(payload, dict), "短路径包须为对象")
	if "source" in payload:
		payload = payload.copy()
		short = payload.pop("source")
		text = expand_source(short)
		require(parse_source(text) == model and source_sheet(text) == short, "简表不匹配")
	rows = payload.get("paths")
	require(isinstance(rows, list) and len(rows) <= 512, "短包路径数量异常")
	packet = dict(payload, paths=[list(r) if isinstance(r, str) and len(r) <= 128 else r
								  for r in rows])
	if "limits" in payload:
		require(isinstance(payload["limits"], dict), "短包限额须为对象")
		packet["limits"] = {**DEFAULTS, **payload["limits"]}
	result = unpack_paths(model, packet)
	require(digest(brief_paths(model, result)) == digest(payload), "短路径包字段不一致")
	return result
