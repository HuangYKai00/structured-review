"""按已核实信号选范围，仅生成候选。"""
import re
from collections import defaultdict
from path_search import _reachable
from path_target import route
from snapshot import require


def _scope(model, target, observe):
	# 仅目标前可达到的写入和守卫可能改变前态；保留调用方顺序。
	reverse, relevant = defaultdict(list), set()
	entry = None
	for edge in model["edges"]:
		reverse[edge["to"]].append(edge["from"])
		if edge["id"] == target:
			entry = edge["from"]
	before = _reachable(reverse, [entry], lambda: False)
	for edge in model["edges"]:
		if edge["to"] in before or edge["id"] == target:
			relevant.update(edge["guard"])
			if edge["to"] in before:
				relevant.update(edge["set"])
	return [*observe, *sorted(relevant.difference(observe))]


def choose(model, signals, *, target=None, observe=(), pairs=False, allow_long=False):
	mode = route(signals, adaptive=True, requested=target is not None or pairs)
	if mode == "direct":
		return dict(mode=mode, options=None)
	if model is None or mode == "source":
		return dict(mode="source", options=None)
	options = dict(max_steps=24 if allow_long and mode == "deep" else 12)
	if target is not None:
		options.update(target=target, observe=_scope(model,target,observe))
	else:
		require(not observe, "观察须指定目标")
		options["pairs"] = pairs or mode == "deep"
	return dict(mode=mode, options=options)


def _blocks(lines):
	# 匹配同种且不短于开头的围栏，跳过示例内的命名段。
	fence = ""
	for n,line in enumerate(lines):
		if not fence:
			match = re.match(r" {0,3}([~]{3,}|[`]{3,})", line)
			if match:
				fence, start = match[1], n
		elif re.fullmatch(r" {0,3}"+fence+fence[0]+r"*[ \t]*",line):
			yield start, n
			fence = ""
	if fence:
		yield start, None


def section(text, name):
	if name is None:
		return text, {}
	lines = text.splitlines()
	tag = "```review:" + name
	hits = [(a,b) for a,b in _blocks(lines) if lines[a] == tag]
	require(name.strip() and len(hits) == 1, "需唯一命名的 review 块")
	start,end = hits[0]
	require(end and lines[end] == "```" and end > start+1, "缺少完整的 review 块")
	return "\n".join(lines[start+1:end]), {"section":[name,start+2,end]}
