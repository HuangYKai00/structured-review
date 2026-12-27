"""受控流程文本。固定入口 0、终点 9、需求 R，其他约定须用显式模型。"""
import re

from model_schema import normalize
from snapshot import require, unique

_STEP = re.compile(
	r"([A-Z])·([一-鿿]{1,32}(?:/[一-鿿]{1,32})?)"
	r"(?:([0-8])[到→]([0-9])|从([0-8])转([0-9]))"
	r"(?:要求([a-z]=[01](?:且[a-z]=[01]){0,25}))?"
	r"(?:，([a-z](?:置位|清零)(?:、[a-z](?:置位|清零)){0,25}))?"
)


def _edge(sentence, number):
	match = _STEP.fullmatch(sentence.strip())
	require(match, f"第 {number} 条转换不符合受控语法，请核对原文")
	key, action, src, dst, begin, end, guard, writes = match.groups()
	require(not re.search("从|初值|要求|仅当|置位|清零", action), f"{key} 动作含保留字")
	pre = unique((v[0], v[2] == "1") for v in guard.split("且")) if guard else {}
	post = unique((v[0], v[1:] == "置位") for v in writes.split("、")) if writes else {}
	return {"id": key, "action": action, "from": src or begin, "to": dst or end,
			"guard": pre, "set": post, "requirements": ["R"], "evidence": key,
			"modules": [action.split("/")[0]] if "/" in action else []}


def expand_source(view):
	"""恢复受控原文。初值独立保留，未知值 ? 不参与守卫解码。"""
	require(isinstance(view,str) and len(view)<=16384, "受控简表无效")
	head, _, body = view.partition(";")

	def flags(match):
		write, bits = match.groups()
		pairs = zip(bits[::2], bits[1::2])
		if write:
			return "，" + "、".join(k + ("置位" if v=="1" else "清零") for k,v in pairs)
		return "要求" + "且".join(k+"="+v for k,v in pairs)

	body = re.sub("([A-Z])", r"\1·", body.replace(";","。"))
	return head + "。" + re.sub("(>?)((?:[a-z][01])+)", flags, body)


def source_sheet(text):
	# 只压缩已解析原文。保留动作、模块、箭头形式与空白，逐字核对。
	short = re.sub(r"(?:要求|且)([a-z])=", r"\1", text)
	short = short.translate(str.maketrans("，。",">;","·、")).replace("清零","0").replace("置位","1")
	require(expand_source(short) == text, "简表无法还原，请核对原文")
	return short


def parse_source(text):
	"""例：初值x?。A·柜台/确认从0转1要求x=1，x清零。B·完成1→9。"""
	require(isinstance(text, str) and len(text) <= 16384, "受控文本限 16384 字符")
	head, *rows = text.removeprefix("\ufeff").strip().split("。")
	require(re.fullmatch(r"初值(?:[a-z][01?]){1,26}", head), "首句须完整声明布尔初值")
	require(2 <= len(rows) <= 27 and not rows[-1], "需要 1 至 26 条以句号结束的转换")
	initial = unique((k, {"0": False, "1": True, "?": None}[v]) for k, v in zip(head[2::2], head[3::2]))
	edges = [_edge(row, n) for n, row in enumerate(rows[:-1], 1)]
	starts = {e["from"] for e in edges}
	ends = {e["to"] for e in edges}
	require("0" in starts and "9" in ends, "需明确从 0 出发及到达 9 的转换")
	require(ends - starts == {"9"}, "存在未声明后续转换的非终点")
	modules = dict.fromkeys(m for e in edges for m in e["modules"])
	return normalize(dict(version=2, start="0", terminals=["9"], states=sorted(starts | ends),
						  requirements=["R"], modules=modules, initial=initial, edges=edges))
