"""校验问题身份、定级及验收关联。"""
from snapshot import require, digest
from verdict import DEFECT, BLOCK, verdict
from severity import check_reproduction, classify
from round_checks import (PHASES, METHODS, nonempty, fields, evidence_key, check_round,
						  check_matrix, compare_matrix, check_reuse)

KEYS = "requirement node trigger cause"
COMMON = "title level grade source evidence"
DETAIL = "location expected actual impact fix verify"
LEVELS = DEFECT | {"S", "N", "R"}
SOURCES = {"首轮", "漏检", "回归", "复发", "需求变化", "扩围", "待定", "建议"}


def check_blocking(item, checks):
	linked = (checks[k] for k in item.get("check_ids", []) if k in checks)
	failed = any(c["required"] and c["result"] == "fail" for c in linked)
	if item["level"] in DEFECT and failed:
		require(item["blocking"], "违反必要项的缺陷必须阻塞")
	return failed


def check_links(f, checks, phase, *, new=False):
	ids = f.get("check_ids", [])
	require(isinstance(ids, list) and all(map(nonempty, ids)), "check_ids 必须为编号数组")
	require(len(set(ids)) == len(ids), "check_ids 重复")
	require(all(k in checks for k in ids), "关联检查项不存在")
	failed = check_blocking(f, checks)
	# R 不推断因果，必要项失败仍独立阻塞。
	if "severity_basis" in f and f["level"] != "R":
		require(f["severity_basis"]["required_failed"] == failed, "定级与关联必要项的失败记录不一致")
	if new and phase != "initial":
		require(f["level"] not in ("S", "N"), "首审之外不新增建议或额外需求")
		require(f["source"] != "扩围", "扩围需另启获准周期")
		if phase == "acceptance":
			require(any(checks[k]["required"] for k in ids), "验收新增问题须关联必要条件")


def fingerprint(f):
	fields(f, KEYS)
	return digest([" ".join(f[k].casefold().split()) for k in KEYS.split()])


def _check_basis(f):
	basis = f["severity_basis"]
	if "reproduction" in f:
		proof = f["reproduction"]
		require(isinstance(basis, dict) and basis.get("reproduction", proof) == proof,
				"实测记录与定级依据不一致")
		basis = dict(basis, reproduction=proof)
	result = classify(basis)
	keys = ("level", "grade") if result["level"] == "R" else ("level", "grade", "blocking")
	require(all(f.get(k) == result[k] for k in keys), "问题与定级依据不一致")


def validate_finding(f):
	fields(f, COMMON)
	key = fingerprint(f)
	require(f["level"] in LEVELS and f["source"] in SOURCES, "未知类型或来源")
	require(f["grade"] in {"E0", "E1", "E2", "E3"}, "未知证据等级")
	require(f["level"] != "R" or f["grade"] == "E1", "风险 R 须用 E1 并注明补证缺口")
	check_reproduction(f)
	if "blocking" in f:
		require(type(f["blocking"]) is bool, "blocking 必须为布尔值")
	if "severity_basis" in f:
		_check_basis(f)
	if f["level"] in DEFECT:
		fields(f, DETAIL)
		require(f["grade"] in {"E2", "E3"}, "缺陷必须有 E2/E3 证据")
		require(type(f.get("blocking")) is bool, "缺少是否影响必要条件")
		require(f["level"] not in BLOCK or f["blocking"], "严重缺陷必须阻塞")
	return key


def current_fields(f):
	allowed = f"{KEYS} {COMMON} check_ids severity_basis reproduction"
	if f["level"] in DEFECT:
		allowed += f" {DETAIL} blocking"
	elif f["level"] == "R":
		allowed += " blocking"
	return {k: f[k] for k in allowed.split() if k in f}
