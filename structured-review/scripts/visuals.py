"""离线快照与流程图。"""
import base64
import hashlib
import html
from pathlib import Path
import re

from report import check_evidence, TITLES, dump
from snapshot import require
from round_checks import nonempty


def _edge(e,nodes):
	return (isinstance(e,dict) and e.keys()<={"from","to","action","failure","evidence"}
			and nonempty(e.get("action")) and type(e.get("failure",False)) is bool
			and isinstance(e.get("evidence",""),str)
			and all(nonempty(e.get(k)) and e[k] in nodes for k in ("from","to")))


def _unseen(m):
	require(isinstance(m,dict) and m.keys()=={"start","states","edges"},"流程字段无效")
	states,start,edges = m["states"],m["start"],m["edges"]
	require(isinstance(states,list) and all(map(nonempty,states)),"状态须为字符串数组")
	graph = {s:[] for s in states}
	require(len(states)==len(graph) and nonempty(start) and start in graph,"状态重复或入口无效")
	require(isinstance(edges,list),"edges 应为数组")
	for n,e in enumerate(edges,1):
		require(_edge(e,graph),f"第 {n} 条边字段或引用无效")
		graph[e["from"]].append(e["to"])
	todo = [start]
	while todo:
		todo.extend(graph.pop(todo.pop(),()))
	return graph


def _label(text):
	def safe(m):
		c = m[0]
		if "!" <= c <= "~":
			return chr(ord(c)+0xFEE0)
		return c if c.isprintable() else " "
	return re.sub(r"[^\w .-]",safe,text)


def _diagram(m):
	unseen = _unseen(m)
	names = {s:f"S{i}" for i,s in enumerate(m["states"])}
	lines,styles = ["flowchart LR"],[]
	def mark(s):
		return "不可达 · " if s in unseen else "入口 · " if s==m["start"] else ""
	for s,node in names.items():
		lines.append(f'  {node}["{mark(s)}{_label(s)}"]')
		if s in unseen:
			lines.append(f"  style {node} fill:#eef0f4,stroke:#687386,stroke-dasharray:4 3")
	for n,e in enumerate(m["edges"]):
		failed = e.get("failure")
		flags = ("失败 · " if failed else "") + ("" if nonempty(e.get("evidence")) else "缺证据 · ")
		lines.append(f'  {names[e["from"]]} -->|"{flags}{_label(e["action"])}"| {names[e["to"]]}')
		if flags:
			color = "#bf4037" if failed else "#a26601"
			styles.append(f"  linkStyle {n} stroke:{color},stroke-width:2px")
	return dict(model=m,unreachable=sorted(unseen),source="\n".join(lines+styles))


def _cell(v):
	return " ".join(html.escape("未记录" if v is None else str(v)).replace("|","｜").splitlines())


def flow(model=None,history=None):
	if model is not None:
		return _diagram(model)["source"]
	lines = ["未提供状态模型，保留检查表。\n\n| 条件 | 预期 | 结果 | 证据 |\n|---|---|---|---|"]
	checks = history and history[-1].get("checks")
	if not isinstance(checks,list) or not checks:
		lines.append("| 未记录 | — | — | — |")
	else:
		for c in checks:
			if isinstance(c,dict):
				row = [c.get("id"),c.get("expected"),c.get("result"),check_evidence(c)]
				lines.append("| "+" | ".join(map(_cell,row))+" |")
			else:
				lines.append("| 未记录 | — | — | 检查项缺失 |")
	return "\n".join(lines)


def html_report(history,model=None):
	require(history,"无审查记录")
	keys = "revision phase standalone_acceptance verdict scope basis stop time changes checks issues unavailable".split()
	rows = [{k:r[k] for k in keys if k in r} for r in history]
	data = dict(rounds=rows,titles=TITLES,graph=None if model is None else _diagram(model))
	page = (Path(__file__).parents[1]/"templates/dashboard.html").read_text("utf8")
	script = page.split("<script>")[1].split("</script>")[0]
	sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
	safe = dump(data, separators=(",",":")).replace("&","\\u0026").replace("<","\\u003c").replace(">","\\u003e")
	return page.replace("@@DIGEST@@",sha).replace("@@DATA@@",safe)
