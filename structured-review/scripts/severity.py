"""按已核实的影响定级。不能从自由文本猜测数据是否可恢复。"""
from verdict import BLOCK
from snapshot import require
from round_checks import nonempty, placeholder

IMPACTS = {
	"outage": ("P0", "系统整体不可用"),
	"loss": ("P0", "已证实不可逆数据丢失"),
	"core": ("P1", "核心目标受阻且无等价路径"),
	"local": ("P2", "已证实局部违约"),
	"minor": ("P3", "不影响含义和操作的轻微偏差"),
}


def check_reproduction(item):
	"""只核字段，真实性另查原始记录。"""
	if item.get("grade") != "E3":
		require("reproduction" not in item, "仅 E3 可附实测记录 reproduction")
		return
	proof = item.get("reproduction")
	keys = {"origin", "environment", "steps", "result"}
	require(isinstance(proof, dict) and set(proof) == keys, "E3 须附实测记录 reproduction，含来源、环境、操作和结果")
	require(proof["origin"] in ("provided", "executed"), "E3 来源须为 provided 或 executed")
	for key in ("environment", "steps", "result"):
		require(nonempty(proof[key]) and not placeholder(proof[key]), f"E3 缺少 {key}")


def _check_facts(facts):
	require(isinstance(facts, dict), "定级依据须为对象")
	allowed = {"impact", "grade", "required_failed", "evidence", "recovery", "alternative", "reproduction"}
	require(facts.keys() <= allowed, "未知定级字段")
	grade, impact = facts.get("grade"), facts.get("impact")
	require(grade in ("E1", "E2", "E3"), "定级须给证据等级 E1/E2/E3")
	check_reproduction(facts)
	require(nonempty(facts.get("evidence")), "缺少定位证据")
	failed = facts.get("required_failed")
	require(type(failed) is bool, "required_failed 须为布尔值")
	require(("alternative" not in facts or impact == "core") and
			("recovery" not in facts or impact == "loss"), "防护字段与影响类型不匹配")
	return grade, impact, failed


def classify(facts):
	grade, impact, failed = _check_facts(facts)
	if grade == "E1" or impact == "unknown":
		require(not failed and impact == "unknown" and grade == "E1", "仅推测用 E1、unknown，不能宣称必要项失败")
		return dict(level="R", blocking=False, grade=grade, reason="证据不足，关联必要项时待验证")
	require(impact in IMPACTS, "未知影响类型")
	if impact == "loss":
		require(facts.get("recovery") == "impossible", "须证实不可恢复，仅证清空请按已证范围判断")
	if impact == "core":
		require(facts.get("alternative") == "none", "须排除等价路径才能确认核心阻断")
	level, reason = IMPACTS[impact]
	return dict(level=level, blocking=failed or level in BLOCK, grade=grade, reason=reason)
