"""审查记录命令行。默认读取，只有 record 落盘。"""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from ledger import advance
from lifecycle import history_evidence
from round_checks import ProofIndex
from sweep import sweep
from convergence import converge
from matrix import matrix
from root_audit import audit
from rule_coverage import coverage
from holdout import holdout
from restart import restart
from release_review import release_review
from contract_checks import contracts
from entry_inventory import inventory
from mutation_check import mutation
from necessity import necessity
from repair_guard import repair_guard
from counterexamples import counterexamples
from counter_run import counter_check
from history_check import history_check
from behavior_diff import diff_check
from probe_run import inspect_record
from dimensions import dimensions
from queries import read_latest
from receipt import Receipt
from review_args import parse_args
from report import render
from snapshot import local, parse_input, require, snapshot, diff, digest
from project_rules import load_rules, compare_rules, path_conflicts
from retrospective import retrospective, missing_fields, history_conflicts
from visuals import flow, html_report
from severity import classify
from model import parse_model
from source_model import parse_source
from model_pack import pack_model
from path_brief import path_view
from path_pack import replay
from path_target import route
from path_policy import choose, section
from paths import generate_paths
from insights import impact, impact_scope, patterns


def _validate(last, row, receipt, critical):
	if receipt is None:
		return missing_fields(row, critical=critical) or history_conflicts(last, row)
	gaps, stats = receipt.append(row)
	return gaps if critical else gaps + stats


def _append_history(last, item, failures, receipt):
	gaps = _validate(last, item, receipt if isinstance(receipt, Receipt) else None, True)
	require(not gaps, f"旧记录缺少续写字段或历史冲突，仅可读取。第 {item['revision']} 轮 {gaps[:3]}")
	if isinstance(receipt, list):
		receipt.append(item)
	if failures is not None:
		failures.add(item)
		for issue in item["issues"]:
			failures.seen.update(history_evidence(h for h in issue["history"] if h["round"]==item["revision"]))


def read_history(root, folder, history=None, *, for_append=False, conflicts=None, failures=None):
	last = {}
	if not folder.exists():
		return last
	require(folder.is_dir() and (folder / ".structured-review-v1").is_file(),
			"已有目录不是本工具的台账，禁止覆盖")
	for n, p in enumerate(sorted(folder.glob("R*.json")), 1):
		require(p.name == f"R{n:06d}.json", "轮次记录不连续")
		item = json.loads(local(root, p.relative_to(root)).read_text(encoding="utf-8"))
		require(item["previous"] == digest(last) and item["revision"] == n, "历史链错误")
		signature = item.pop("checksum")
		require(digest(item) == signature, "台账内容已变，不能继续写入")
		item["checksum"] = signature
		if for_append:
			_append_history(last, item, failures, history)
		elif conflicts is not None:
			conflicts.extend(f"第 {n} 轮历史冲突 {key}" for key in history_conflicts(last, item))
		if not for_append and history is not None:
			history.append(item)
		last = item
	return last


def save(root, folder, prev, item, rules=None):
	if not folder.exists():
		folder.mkdir(parents=True, exist_ok=False)
		(folder / ".structured-review-v1").touch(exist_ok=False)
	lock = folder / ".record.lock"
	with lock.open("x", encoding="utf-8") as f:
		f.write(str(os.getpid()))
	try:
		require(read_history(root, folder) == prev, "并发写入，请重新读取")
		require(load_rules(root) == rules, "项目规则已变化，请重核")
		require(snapshot(root, item["snapshot"]["paths"]) == item["snapshot"], "写入前输入发生变化")
		item["previous"] = digest(prev)
		item["checksum"] = digest(item)
		target = folder / f"R{item['revision']:06d}.json"
		require(not target.exists(), "禁止覆盖旧记录")
		with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as f:
			json.dump(item, f, ensure_ascii=False, indent=2)
		os.replace(f.name, target)
	finally:
		lock.unlink()


def check_conflicts(conflicts):
	require(not conflicts, "；".join(conflicts))


def read_input(root, inputs, rules):
	require(len(inputs) == 1, "请提供单个项目内文件或 - 读取标准输入")
	if inputs[0] == "-":
		return sys.stdin.read()
	check_conflicts(path_conflicts(rules, inputs))
	return local(root, inputs[0]).read_text(encoding="utf-8-sig")


def request_data(root, inputs, rules=None):
	return parse_input(read_input(root, inputs, rules))


def _encode(data):
	return json.dumps(data, ensure_ascii=False, allow_nan=False).encode()


def new_round(root, folder, prev, args, *, earlier_failures=None, receipt=None):
	rules = load_rules(root)
	req = request_data(root, args.inputs, rules)
	check_conflicts(compare_rules(rules, req)["conflicts"])
	out = advance(prev, req, snapshot(root, req["paths"]), earlier_failures=earlier_failures)
	if rules:
		out["project_rules"] = rules
	# 创建目录前统一验证预演和落盘结果。
	check = json.loads(_encode(out))
	gaps = _validate(prev, check, receipt, False)
	require(not gaps and check == out, f"候选记录无法完整读取 {gaps[:3]}")
	render(check)
	record = args.action == "record"
	response = receipt.view(record) if receipt else out
	if receipt:
		_encode(response)
	if record:
		save(root, folder, prev, out, rules)
	return response


def rules_or_grade(root, args):
	rules = load_rules(root)
	inputs = [args.case, *args.inputs] if args.case else []
	data = request_data(root, inputs, rules) if inputs else None
	checks = {"matrix":matrix,"audit":audit,"converge":converge,"coverage":coverage,"holdout":holdout,
			  "restart":restart,"release":release_review,"contracts":contracts,"mutation":mutation,
			  "necessity":necessity,"protect":repair_guard,"counter":counterexamples,"counter-check":counter_check,
			  "history-check":history_check,"probe-view":inspect_record,"diff-check":diff_check,"dimensions":lambda d:dimensions(**d)}
	if args.action == "inventory":
		return inventory(root, data, rules)
	if args.action in checks:
		return checks[args.action](data)
	if args.action == "sweep":
		return sweep(data)
	if args.action == "route":
		return {"route": route(data)}
	if args.action == "grade":
		return classify(data)
	require(not inputs or isinstance(data, dict), "请求须为对象")
	return compare_rules(rules, data)


def history_view(root, history, args):
	require(history, "无历史记录")
	if args.action in ("retrospective", "patterns"):
		require(not args.inputs, "复盘不接受其他参数")
		return patterns(history) if args.action == "patterns" else retrospective(history)
	model = parse_model(read_input(root, args.inputs, load_rules(root)), diagram=True) if args.inputs else None
	if args.action == "flow":
		return flow(model, history)
	views = []
	previous = {}
	for row in history:
		views.append(dict(row, unavailable=missing_fields(row) + history_conflicts(previous, row)))
		previous = row
	return html_report(views, model)


def plan_view(root, args):
	require(args.action in ("impact","replay") or not args.inputs, "模型命令有多余参数")
	rules = load_rules(root)
	auto = getattr(args,"auto",None)
	if auto:
		signals = request_data(root,[auto],rules)
		mode = route(signals,adaptive=True,requested=any((args.target is not None,args.pairs)))
		if mode in ("source","direct"):
			return dict(mode=mode,executed=False)
	model, location, text = _load_model(root,args,rules)
	if args.action == "replay":
		return replay(model,args.inputs)
	if args.action == "impact":
		return _impact(model,args)
	if args.action == "model":
		return pack_model(model) if args.packed else model
	result = _auto(model,signals,args) if auto else generate_paths(model,**args.limits)
	view = path_view(model,result,args,text)
	return dict(location,plan=view) if location else view


def _load_model(root,args,rules):
	text, location = section(read_input(root,[args.case],rules),getattr(args,"section",None))
	parse = parse_source if getattr(args,"source_text",False) else parse_model
	return parse(text), location, text


def _auto(model,signals,args):
	from time import monotonic
	start = monotonic()
	plan = choose(model,signals,target=args.target,observe=args.observe,pairs=args.limits.get("pairs"))
	if plan["options"] is None:
		return dict(mode=plan["mode"],executed=False)
	options = dict(plan["options"], priority=len(args.observe))
	options.update((k,v) for k,v in args.limits.items() if k!="observe")
	if options["max_steps"] != 24 or "time_ms" in options:
		return generate_paths(model,**options)
	return _extend(model,options,start+1,monotonic)


def _extend(model,options,deadline,clock):
	first = generate_paths(model,**dict(options,max_steps=12))
	left = int((deadline-clock())*1000)
	stops = set(first["stopped"])
	if options.get("target") or any(not p["terminal"] for p in first["paths"]):
		stops.discard("max_paths")
	if stops != {"max_steps"}:
		return first
	if left > 0:
		full = generate_paths(model,**options,time_ms=left)
		if "time_ms" not in full["stopped"]:
			full["limits"]["time_ms"] = 1000
			return full
	first["stopped"].append("time_ms")
	if "pairs" in first:
		first["pairs"]["truncated"] = first["stopped"].copy()
	return first


def _impact(model,args):
	scope = impact_scope(model, args.inputs)
	uncertain = (not set(args.inputs) <= model["modules"].keys() or None in model["modules"].values()
				 or any(not e["modules"] for e in model["edges"]))
	result = generate_paths(model, focus=set(scope["affected_edges"]), conservative=uncertain, **args.limits)
	return {**impact(model, result, args.inputs, scope=scope), "limits": result["limits"],
			"stopped": result["stopped"], "executed": False}


def _case_folder(root, args):
	reserved = os.path.isreserved(args.case) if hasattr(os.path, "isreserved") else Path(args.case).is_reserved()
	require(re.fullmatch(r"[\w-]{1,96}", args.case) and not reserved,
			"功能标识只能用字母、数字、中文、下划线和短横线，禁止设备名")
	try:
		rules = load_rules(root)
	except ValueError:
		# 保留 V1.1 对配置损坏时用 show 恢复原始记录的约定。
		if args.action != "show":
			raise
		rules = None
	check_conflicts(path_conflicts(rules, [f"reviews/{args.case}"]))
	return local(root, Path("reviews") / args.case)


def _scan(root, args, prev):
	saved = prev.get("snapshot")
	paths = args.inputs or (saved.get("paths") if isinstance(saved, dict) else [])
	check_conflicts(path_conflicts(load_rules(root), paths))
	now = snapshot(root, paths)
	valid = isinstance(saved, dict) and isinstance(saved.get("files"), dict)
	changes = diff(saved, now) if valid else (None if prev else diff({}, now))
	return {"revision": prev.get("revision", 0), "paths": now["paths"], "token": now["token"],
			"changes": changes, "stop": prev.get("stop", []),
			"missing": [p for p, h in now["files"].items() if h == "missing"]}


def _round_view(root, folder, args):
	if args.action == "receipt":
		receipt = Receipt(args.case, getattr(args, "since", None))
		read_history(root, folder, receipt)
		return receipt.view(True)
	receipt = Receipt(args.case) if getattr(args, "receipt", False) else None
	failures = ProofIndex()
	prev = read_history(root, folder, receipt, for_append=True, failures=failures)
	return new_round(root, folder, prev, args, earlier_failures=failures, receipt=receipt)


def run(root, args):
	if args.action in ("model", "paths", "impact", "replay"):
		return plan_view(root, args)
	if args.action in ("rules", "grade", "route", "sweep", "converge", "matrix", "audit", "coverage",
					   "holdout", "restart", "release", "inventory", "contracts", "mutation", "necessity", "protect", "counter", "counter-check", "dimensions", "diff-check", "probe-view", "history-check"):
		return rules_or_grade(root, args)
	folder = _case_folder(root, args)
	if args.action in ("retrospective", "patterns", "html", "flow"):
		history = []
		read_history(root, folder, history)
		return history_view(root, history, args)
	if args.action in ("preview", "record", "receipt"):
		return _round_view(root, folder, args)
	conflicts = None if args.action in ("show", "scan") else []
	prev = read_history(root, folder, conflicts=conflicts)
	if args.action == "scan":
		return _scan(root, args, prev)
	return read_latest(prev, args, conflicts)


def main():
	args = parse_args()
	out = run(Path.cwd().resolve(), args)
	if isinstance(out, str):
		print(out)
		return
	compact = (args.compact or args.packed or args.brief or args.receipt
			   or args.action in ("summary", "issues", "changes", "pending", "receipt"))
	print(json.dumps(out, ensure_ascii=False, indent=None if compact else 2,
					 separators=(",", ":") if compact else None))


if __name__ == "__main__":
	try:
		main()
	except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError) as e:
		print("未完成审查记录：" + str(e), file=sys.stderr)
		sys.exit(2)
