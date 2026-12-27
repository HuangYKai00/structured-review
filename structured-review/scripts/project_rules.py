"""只读比对项目规则，配置不授予权限。"""
from pathlib import PureWindowsPath

from snapshot import local, parse_input, require
from round_checks import METHODS, PHASES, nonempty

SOURCE = ".structured-review.json"
DEPTHS = ("quick", "standard", "deep")
FIELDS = {"version", "exclude", "phases", "max_depth", "required_checks"}


def _parts(name):
	require(nonempty(name), "路径须为非空字符串")
	path = PureWindowsPath(name)
	require(not path.anchor and not any(c in name for c in ':*?"<>|\0\r\n'),
			f"仅接受项目内相对路径 {name!r}")
	require(not any(p.endswith((" ", ".")) for p in path.parts), f"路径含上级或无效尾字符 {name!r}")
	return tuple(map(str.casefold, path.parts))


def _validate_conditions(items):
	require(isinstance(items, list), "required_checks 须为数组")
	seen = set()
	for i, c in enumerate(items):
		label = f"required_checks[{i}]"
		require(isinstance(c, dict) and c.keys() == {"id", "method", "expected"},
				f"{label} 仅填写 id、method 和 expected")
		require(nonempty(c["id"]) and nonempty(c["expected"]), f"{label} 编号和预期不能为空")
		require(c["method"] in METHODS, f"{label}.method 无效")
		require(c["id"] not in seen, f"{label} 编号重复")
		seen.add(c["id"])


def _validate(rules):
	require(isinstance(rules, dict), "规则须为对象")
	require(type(rules.get("version")) is int and rules["version"] == 1, "version 须为整数 1")
	extra = sorted(rules.keys() - FIELDS)
	require(not extra, f"不支持字段 {extra!r}")
	require(rules.get("max_depth", "deep") in DEPTHS, "max_depth 无效")
	phases = rules.get("phases", PHASES)
	require(isinstance(phases, list) and phases and all(p in PHASES for p in phases), "phases 无效")
	require(len(set(phases)) == len(phases), "phases 重复")
	excluded = rules.get("exclude", [])
	require(isinstance(excluded, list), "exclude 须为数组")
	parts = [_parts(n) for n in excluded]
	require(all(parts) and len(set(parts)) == len(parts), "exclude 不接受项目根目录或重复路径")
	_validate_conditions(rules.get("required_checks", []))


def load_rules(root):
	try:
		path = local(root.resolve(), SOURCE)
		try:
			path.stat()
		except FileNotFoundError:
			return None
		require(path.is_file(), "规则路径必须是普通文件")
		rules = parse_input(path.read_text("utf-8-sig"))
		_validate(rules)
		return rules
	except (ValueError, OSError, RecursionError) as exc:
		raise ValueError(f"{SOURCE} 无效，{exc}") from exc


def path_conflicts(rules, paths):
	if not (rules or {}).get("exclude"):
		return []
	require(isinstance(paths, list), "请求 paths 须为数组")
	excluded = [(name, _parts(name)) for name in rules["exclude"]]
	conflicts = []
	for name in paths:
		parts = _parts(name)
		for origin, skip in excluded:
			n = min(len(parts), len(skip))
			if parts[:n] == skip[:n]:
				conflicts.append(f"{SOURCE} exclude {origin!r} 与请求 paths {name!r} 范围重叠")
	return conflicts


def _check_conflicts(rule, checks):
	key = rule["id"]
	prefix = f"{SOURCE} required_checks[{key}]"
	found = [c for c in checks if c.get("id") == key]
	if len(found) != 1:
		yield f"{prefix} 在请求 checks 中缺失或重复"
		return
	get = found[0].get
	if get("required") is not True or get("result") == "excluded":
		yield f"{prefix} 必要条件被请求 checks 降级或排除"
	if get("expected") != rule["expected"]:
		yield f"{prefix}.expected {rule['expected']!r} 与请求预期 {get('expected')!r} 冲突"
	declared = get("method", "static")
	if declared != rule["method"]:
		yield f"{prefix}.method 要求 {rule['method']}，请求 method 为 {declared!r}"
	elif get("result") in ("pass", "fail") and get("observed", "static") != declared:
		yield f"{prefix}.method 要求 {declared}，请求 observed 不符，条件须标为 pending"


def compare_rules(rules, request=None):
	conflicts = []
	out = dict(source=SOURCE if rules else None, rules=rules, conflicts=conflicts)
	if not rules or request is None:
		return out
	require(isinstance(request, dict), "请求须为对象")
	conflicts.extend(path_conflicts(rules, request.get("paths", [])))
	phase = request.get("phase")
	if phase not in rules.get("phases", PHASES):
		conflicts.append(f"{SOURCE} phases 不包含请求 phase {phase!r}")
	depth, limit = request.get("depth", "standard"), rules.get("max_depth", "deep")
	if depth not in DEPTHS or DEPTHS.index(depth) > DEPTHS.index(limit):
		conflicts.append(f"{SOURCE} max_depth 为 {limit}，请求 depth {depth!r} 无效或超限")
	checks = request.get("checks", [])
	require(isinstance(checks, list) and all(isinstance(c, dict) for c in checks), "请求 checks 须为对象数组")
	for rule in rules.get("required_checks", []):
		conflicts.extend(_check_conflicts(rule, checks))
	return out
