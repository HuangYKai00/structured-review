"""审查记录命令行。默认读取，只有 record 落盘。"""
import argparse

from queries import STATES
from snapshot import require
from validate import SOURCES
from verdict import DEFECT


def check_output_options(args):
	for field, actions in {
		"receipt": ("preview", "record"), "blocking": ("report",),
		"section": ("model","paths","replay"), "auto": ("paths",),
		"compact": ("paths",), "source_text": ("model","paths","replay"), "packed": ("model", "paths"),
	}.items():
		require(not getattr(args, field) or args.action in actions,
				f"--{field.replace('_','-')} 仅限 {'、'.join(actions)}")
	require(args.since is None or args.action == "receipt" and args.since >= 0, "--since 仅限 receipt 且非负")
	require(args.action != "receipt" or not args.inputs, "回执不接受其他参数")
	require(args.known_model is None or (args.packed or args.brief) and args.action == "paths",
			"仅 paths --packed 或 --brief 可复用模型")


def path_options(args):
	if args.action != "paths":
		require(not (args.pairs or args.observe or args.target is not None or args.brief), "路径选项仅限 paths")
	elif args.pairs:
		args.limits["pairs"] = True
	elif args.target is not None:
		args.limits.update(target=args.target, observe=args.observe)
	require(not args.observe or args.target is not None, "--observe 需要 --target")


def _selectors(ap):
	add = ap.add_argument
	filters = dict(state=STATES, level=sorted(DEFECT | {"R","N","S"}), source=sorted(SOURCES), check=None)
	for key, choices in filters.items():
		add("--"+key, choices=choices, help="issues 组合筛选")
	budgets = ("max_steps", "max_paths", "time_ms")
	for flag in budgets:
		add("--"+flag.replace("_", "-"), type=int, help="paths 或 impact 预算")
	mode = ap.add_mutually_exclusive_group()
	for name, desc in dict(compact="边号和覆盖", packed="可还原包", brief="持同版表的短包",
						   sheet="受控原文随短包可逆简写，同版免附").items():
		mode.add_argument("--"+name, action="store_true", help=desc)
	return filters, budgets


def parse_args():
	ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False, epilog=(
		"history-check 核对两版历史测试，另列计划外失败与待验证项。"
		"inventory 从指定文件提取入口候选。contracts 生成规则用例、比较逐步观察。mutation 核对定点变异的检出情况。"
		"probe-view 统一核验两类实测。dimensions 提取实现维度。diff-check 核双版差分。counter-check 检查首审与修后实跑记录。counter 从种子生成反例候选并核对行为变化。necessity 逐项撤销必要条件并检查拒绝副作用。protect 比较反例与反向、相邻对照的三版结果。"
		"coverage 核对规则入口。holdout 核对封存及揭晓。restart 核对停修后完整复审。release 对账多个项目与遗留问题。matrix 生成组合。audit 核对独立证据与根因。converge 核对多轮覆盖与停止。sweep 按 entries、probes、checked 列未核组合。route 读布尔 JSON。direct 直判，否则缺 reliable 回原文。cross_module 或 multi_guard 深查，"
		"recovery 有 bounded 则局部否则深查，其余直判。相邻对 conflicts 守卫冲突、uncertain 未决、"
		"uncovered 未选、omitted 省略数。before 按路径和 observe 列写前态，null 未知。截断不证不可达。"))
	add = ap.add_argument
	actions = ("scan show report preview record summary issues issue changes pending rules grade "
			   "flow html retrospective model paths impact patterns route receipt replay sweep converge matrix audit coverage holdout restart release "
			   "inventory contracts mutation necessity protect counter counter-check dimensions diff-check probe-view history-check")
	add("action", choices=actions.split())
	add("case", nargs="?", help="项目内功能标识，或独立命令的输入文件")
	add("inputs", nargs="*")
	filters, budgets = _selectors(ap)
	add("--known-model", help="同版 key，错配回全量")
	add("--source-text", action="store_true", help="严格解析受控中文")
	add("--section", help="唯一 review:名称 块")
	add("--auto", help="路径分流信号 JSON 文件")
	plans = ap.add_mutually_exclusive_group()
	plans.add_argument("--pairs", action="store_true", help="覆盖相邻转换")
	plans.add_argument("--target", help="保留到指定转换的最短见证")
	add("--observe", action="append", default=[], help="观察量，可重复")
	add("--blocking", action="store_true", help="report 逐项附登记的阻塞标记")
	add("--receipt", action="store_true", help="preview 或 record 仅返回短回执，保留完整存档")
	add("--since", type=int, help="receipt 增列指定轮次之后的逐轮差异，0 表示全部")
	args = ap.parse_args()
	if args.sheet:
		args.brief = args.source_text = True
	check_output_options(args)
	args.limits = {k: getattr(args, k) for k in budgets if getattr(args, k) is not None}
	require(args.action in ("paths", "impact") or not args.limits, "预算仅适用于 paths 和 impact")
	path_options(args)
	args.filters = {k: getattr(args, k) for k in filters
					if getattr(args, k) is not None}
	require(args.action == "issues" or not args.filters, "筛选参数只适用于 issues")
	require(args.case or args.action == "rules", "缺少功能标识或输入文件")
	return args
