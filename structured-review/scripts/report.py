"""台账报告。"""
from json import dumps


def dump(v,**kw):
	return dumps(v,ensure_ascii=False,**kw)


TITLES = dict(source="来源",requirement="需求",node="节点",trigger="触发",cause="根因",location="位置",
			  expected="预期",actual="实际",impact="影响",evidence="首次或重分类证据",fix="修复",verify="验证")


def issue_lines(i,*,blocking=False):
	yield "### {id} · {level} · {grade} · {state} · {title}".format_map(i)
	yield ""
	if blocking:
		yield "- 登记阻塞　" + {True:"是",False:"否"}.get(i.get("blocking"),"未记录")
	if i.get("check_ids"):
		yield "- 关联条件　" + "、".join(i["check_ids"])
	for k,title in (("severity_basis","定级依据"),("reproduction","实测记录")):
		if i.get(k):
			yield f"- {title}　{dump(i[k])}"
	yield from fields(i,TITLES)
	for n,h in enumerate(i["history"]):
		yield from event_lines(i,h,blocking,n)
	yield ""


def fields(r,titles,pad=""):
	for k,title in titles.items():
		if r.get(k):
			yield f"{pad}- {title}　{r[k]}"


def event_lines(i,h,blocking,n):
	key = f"第 {h['round']} 次"
	later = h["round"] != i["first"]
	f = h.get("observation",h.get("finding")) or {}
	if "action" in h:
		retry = f" · 修复第 {h['attempt']} 次" if h.get("attempt") else ""
		yield f"- {key} · {h['action']}{retry}　{h['evidence']}"
		yield from fields(h,dict(decision="裁决",reason="理由",caused_by="关联问题"),"  ")
	elif later or blocking and (n or f["evidence"]!=i.get("evidence")):
		yield f"- {key}{'补证' if later else '观察'}　{f['evidence']}"
	yield from proofs(i,f,later,key)


def proofs(i,f,later,key):
	proof = f.get("reproduction")
	if proof and (later or proof != i.get("reproduction")):
		yield f"  - {key} · {f['grade']} 实测记录　{dump(proof)}"


def check_evidence(c):
	text = c.get("evidence")
	return f"{text} · 静态证伪依据　{c['counterexample']}" if c.get("counterexample") else text


def method_label(value):
	return {"static":"静态材料","runtime":"运行实测","foreground":"真实前台"}.get(str(value),"未记录")


def check_rows(checks):
	for c in checks:
		values = [c["id"],"是" if c["required"] else "否",c["expected"],
				  method_label(c.get("method","static")),method_label(c.get("observed")),
				  c.get("environment","未记录"),c["result"],check_evidence(c),c.get("rechecked","")]
		yield "| "+" | ".join(str(v).replace("|","｜").replace("\n"," ") for v in values)+" |"


def render(item, *, blocking=False):
	r = item
	phase = "独立验收" if r.get("standalone_acceptance") else r["phase"]
	header = f"""# 第 {r['revision']} 次记录 · {phase} · {r['verdict']}

{r["scope"]}

依据　{r["basis"]}

{"基准" if r["revision"]==1 else "变化"}路径　{"、".join(r.get("changes",[])) or "无已记录变化"}
影响范围　{r.get("request",{}).get("impact_scope","未记录")}
本轮统计　{dump(r["counts"])}

累计状态　{dump(r["stats"])}

## 覆盖矩阵

| 条件 | 必要 | 预期 | 要求验证 | 实际验证 | 环境 | 结果 | 证据 | 重验说明 |
|---|---|---|---|---|---|---|---|---|"""
	lines = [header,*check_rows(r["checks"]),"","## 问题台账",""]
	for i in r["issues"]:
		lines.extend(issue_lines(i,blocking=blocking))
	if not r["issues"]:
		lines.append("无已登记问题。")
	if r["missing_input"]:
		lines.append("输入缺失或为空，需补齐证据。")
	if "regression" in r:
		g = r["regression"]
		lines.extend(["", "## 历史回归", f"计划内实跑 {g['executed']}/{g['required']}",
					  "失败　"+dump(g["failed"]), "待验证　"+dump(g["pending"]),
					  "已关闭项待复核　"+dump(g.get("recheck", {}))])
	return "\n".join(lines+["","本轮结束　"+("、".join(r["stop"]) or "已完成指定阶段，无自动续跑。"),""])
