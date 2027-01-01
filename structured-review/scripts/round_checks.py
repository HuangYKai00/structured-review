"""轮次、验收矩阵和跨轮证据复用校验。"""
from snapshot import require

PHASES = ["initial", "supplement", "regression", "acceptance"]
METHODS = ("static", "runtime", "foreground")


def nonempty(s):
	return isinstance(s, str) and bool(s.strip())


def _unmeasured(text):
	return "".join(text.split()).strip("。.！!，,；;").casefold() in {
		"未测","未测试","未执行","未验证","待测","待验证","待执行","跳过","已跳过",
		"pending","skip","skipped","unknown","flaky","notrun","nottested","notexecuted"}


def placeholder(text):
	return _unmeasured(text) or "".join(text.split()).strip("。.！!").casefold() in {
		"","未记录","未知","无","-","n/a","null","成功","pass","ok","通过","已验证","测试通过","失败","测试失败","fail","failed","不通过"}


def fields(item, keys):
	require(isinstance(item, dict), "期望对象")
	for key in keys.split():
		require(nonempty(item.get(key)), f"缺少字段 {key}")


def _check_cycle(req, prev):
	phase = req["phase"]
	if not prev:
		require(phase in ("initial", "acceptance"), "无首轮记录，不能伪造增量复审")
	elif phase == "initial":
		fields(req, "restart_authorization")
	else:
		require(not prev["stop"], "周期已停止")
		require(PHASES.index(phase) > PHASES.index(prev["phase"]) or _continuation(req, prev), "阶段重复或倒退")
		require(req["scope"] == prev["scope"] and req["paths"] == prev["snapshot"]["paths"],
				"范围冻结，重设范围需显式重审")


def _continuation(req, prev):
	"""补修、补证沿用原周期，禁止空转或以重开首审清空失败计数。"""
	if req["phase"] != "regression" or prev["phase"] != "regression":
		return False
	if not (prev.get("regression") and req.get("regression")):
		return False
	reason = req.get("continuation")
	require(nonempty(reason) and not placeholder(reason), "续查须说明修复或验证依据")
	actions = {event["action"] for event in req.get("events", [])}
	if req["token"] != prev["snapshot"]["token"]:
		return "fixed" in actions
	return bool(actions & {"failed", "verified", "reopen"}) and "fixed" not in actions


def check_round(req, prev):
	fields(req, "phase basis token scope")
	phase = req["phase"]
	require(phase in PHASES, "阶段无效")
	require(type(req.get("revision")) is int and req["revision"] == prev.get("revision", 0),
			"历史版本变化，请重新读取")
	first = req.get("first_only", False)
	require(type(first) is bool, "first_only 必须为布尔值")
	require(not first or phase == "initial", "限定首轮仅适用于 initial")
	if "impact_scope" in req:
		fields(req, "impact_scope")
	_check_cycle(req, prev)
	for k in ("findings", "events"):
		require(isinstance(req.get(k, []), list), f"{k} 应为数组")
	check_matrix(req.get("checks"))
	if prev and phase != "initial":
		compare_matrix(req, prev)


def _check_method(c, archived):
	mode = c.get("method", "static")
	require(mode in METHODS, "未知验证方法")
	observed = c.get("observed", "static")
	require(observed in METHODS, "未知实际验证方式")
	mismatch = observed != mode
	if c["result"] == "pass":
		require(not mismatch, "必需实测类型不匹配，请标记 pending")
	if archived:
		return
	if mismatch and c["result"] == "fail":
		require(c.get("observed") == "static" and nonempty(c.get("counterexample")),
				"方式不符，须标记 pending，静态直接证伪须明填 observed 和 counterexample")
	else:
		require("counterexample" not in c, "counterexample 仅用于跨方式静态证伪")


def check_matrix(checks, *, archived=False):
	require(isinstance(checks, list) and checks, "缺少完整覆盖矩阵")
	ids = set()
	for c in checks:
		fields(c, "id expected result evidence")
		require(c["id"] not in ids, "验收编号重复")
		ids.add(c["id"])
		require(type(c.get("required")) is bool, "required 必须为布尔值")
		require(c["result"] in {"pass", "fail", "pending", "excluded"}, "未知检查结果")
		require(not (c["required"] and c["result"] == "excluded"), "不能排除必要条件")
		if not archived:
			_check_observation(c)
		_check_method(c, archived)
		for key in ("environment", "rechecked"):
			if key in c:
				fields(c, key)


def _check_observation(c):
	# 旧账只读。验收另查环境和完整结果，其他阶段也不允许把未运行写成通过。
	if c["result"] in ("pass", "fail"):
		for key in ("evidence", "environment"):
			value = c.get(key)
			if nonempty(value) and _unmeasured(value):
				raise ValueError("核查结果与证据矛盾，请标 pending")


def compare_matrix(req, prev):
	current = {c["id"]: c for c in req["checks"]}
	for old in prev["checks"]:
		c = current.get(old["id"])
		require(c and (not old["required"] or c["required"]), "历史条件不能遗漏或降级")
		require(c.get("method", "static") == old.get("method", "static"), "不能替换原验证方式")
		require(c["expected"] == old["expected"] or nonempty(req.get("basis_change")),
				"验收条件变化缺少说明")
	if req["basis"] != prev["basis"]:
		fields(req, "basis_change")


def evidence_key(text):
	return " ".join(text.split()).casefold()


def _same_pass(prior, current):
	return (bool(prior) and prior["result"] == "pass"
			and all(prior.get(k) == current.get(k) for k in ("expected", "required", "environment"))
			and prior.get("method", "static") == current.get("method", "static")
			and evidence_key(prior["evidence"]) == evidence_key(current["evidence"]))


class ProofIndex:
	"""同一材料按检查号及用途追溯。旧账缺字段时不反推。"""
	def __init__(self, *rows):
		self.by_id = {}
		self.seen = set()
		for row in rows:
			self.add(row)

	def add(self, row):
		for c in row.get("checks", ()):
			proofs = self.by_id.setdefault(c["id"], {})
			for role in ("evidence", "counterexample", "rechecked"):
				if nonempty(c.get(role)):
					key = evidence_key(c[role])
					self.seen.add(key)
					proofs[key] = (row.get("revision"), role, c["result"])


def _changed(req, prev, snap):
	return snap != prev["snapshot"] or any(req[k] != prev[k] for k in ("basis", "scope"))


def check_reuse(req, prev, snap, index=None):
	if not prev:
		return
	old = {c["id"]: c for c in prev["checks"]}
	seen = (index or ProofIndex(prev)).seen
	changed = _changed(req, prev, snap)
	for c in req["checks"]:
		if c["result"] != "pass" or evidence_key(c["evidence"]) not in seen:
			continue
		if changed or not _same_pass(old.get(c["id"]), c):
			fields(c, "rechecked")
			require(not placeholder(c["rechecked"]), "重验须给出新结果或理由")
			require(evidence_key(c["rechecked"]) not in seen, "重验说明不能照抄旧材料或自引")
