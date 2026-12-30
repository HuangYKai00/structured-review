"""复核停修后的授权、替换决策和发布证据。"""
from convergence import _fact, _shape
from holdout import _hash, _moment, holdout
from root_audit import audit
from rule_coverage import coverage
from snapshot import require


def _restart(record, history):
    _shape(record, "project scope baseline authorization began changes")
    require(_fact(record["project"]) and _fact(record["scope"]), "缺少项目或本次完整审查范围")
    authorization = record["authorization"]
    _shape(authorization, "time evidence")
    require(_fact(authorization["evidence"]), "停修后须留用户继续修复的授权依据")
    require(_moment(authorization["time"]) <= _moment(record["began"]), "修复开始不得早于授权")
    prior = audit(history)["history"]
    require(prior and prior[-1]["stop"], "没有有效的历史停修，本命令不替代普通复审")
    require(_hash(record["baseline"]) and record["baseline"] == history["experiment"]["rounds"][-1]["version"],
            "重新开始须引用已停修的冻结版本")
    changes = record["changes"]
    owners = {case: root for root, row in history["roots"].items() for case in row["members"]}
    stopped_roots = {owners.get(key, key) for key in prior[-1]["stop"]}
    require(isinstance(changes, dict) and stopped_roots == changes.keys(), "须交代全部已停修问题")
    for key, change in changes.items():
        _shape(change, "constraint before replacement evidence")
        require(all(_fact(v) for v in change.values()), "须说明保留的约束、原决策、替换决策与验证依据")
        require(change["before"].strip() != change["replacement"].strip(), "替换决策不能复述原做法")
        require(key in history["roots"], "重新开始须沿用已停修根因的编号")
        require(change["constraint"] == history["roots"][key]["contract"], "业务约束变化须另行裁决")
    return prior[-1]


def _reviewed(data, record, baseline):
    _shape(data, "attempt reviews")
    attempt = data["attempt"]
    experiment = attempt["experiment"]
    require(experiment["scope"] == record["scope"], "完整复审范围不一致")
    require(record["changes"].keys() <= attempt["roots"].keys(), "正式复审须保留历史根因编号")
    for key, change in record["changes"].items():
        require(attempt["roots"][key]["contract"] == change["constraint"], "复审更改了已承诺约束")
    history = audit(attempt)["history"]
    require(history, "缺正式复审")
    cases = {case for row in attempt["roots"].values() for case in row["members"]}
    require(set(baseline["open"]) <= cases, "复审清单漏掉停修时仍未解决的原检查")
    rounds, receipts = experiment["rounds"], data["reviews"]
    require(isinstance(receipts, list) and len(receipts) == len(rounds), "每轮须绑定执行记录")
    prior = None
    for row, receipt in zip(rounds, receipts, strict=True):
        prior = _receipt(row, receipt, prior)
    return history[-1], rounds[-1]["version"]


def _receipt(row, receipt, prior):
    _shape(receipt, "id time evidence")
    require(receipt["id"] == row["review"] and _fact(receipt["evidence"]), "缺本次独立执行记录")
    time = _moment(receipt["time"])
    require(prior is None or time > prior, "需要两个先后执行并独立留证的复审")
    return time


def _new_suite(request, used):
    """基线、随机值和文件改名均不产生新测试。可复用框架，不可复用测试身份。"""
    suite = request["data"]["reveal"]["suite"]
    files = frozenset(suite["files"].values())
    ids = set(suite["cases"])
    require(files not in used["files"] and not ids.intersection(used["cases"]),
            "已有揭晓文件或用例只能转为公开回归")
    used["files"].add(files)
    used["cases"].update(ids)


def _sealed(rows, record, version, earliest_review, used):
    require(isinstance(rows, list) and rows, "停修后须用新封存组验证")
    started = _moment(record["began"])
    pending = []
    for request in rows:
        require(request.get("action") == "reveal", "必须提交揭晓记录")
        result = holdout(request)
        data = request["data"]
        seal, frozen = data["sealed"], data["frozen"]
        commit = seal["commit"]
        _new_suite(request, used)
        require(commit["project"] == record["project"] and commit["baseline"] == record["baseline"],
                "封存组须对应本项目停修基准")
        require(_moment(seal["time"]) < started < _moment(frozen["time"]) <= earliest_review,
                "先封存，再开始修复，冻结后才复审")
        require(result["version"] == version, "独立测试与当前候选版本不一致")
        if not result["ready"]:
            pending.append(commit["digest"])
    return pending


def _interim_finding(row, version, frozen_at):
    require("finding" in row, "封存组通过时，须有独立复审未通过的证据")
    finding = row["finding"]
    _shape(finding, "id version time evidence")
    require(finding["version"] == version and _fact(finding["id"]) and _fact(finding["evidence"]),
            "独立发现须有冻结版本、原编号及证据")
    require(_moment(frozen_at) <= _moment(finding["time"]) < _moment(row["next_began"]),
            "独立发现须发生在上一批冻结之后、下批开工前")


def _batch_roots(row, outcome, record):
    if outcome["ready"]:
        return {row["finding"]["id"]}
    # 单一停修规则的旧格式可按原编号继承。多根因必须标明失败归属。
    roots = row.get("failed_roots", list(record["changes"]) if len(record["changes"]) == 1 else [])
    require(isinstance(roots, list) and roots and all(_fact(k) for k in roots), "中间批次缺失败根因")
    require(set(roots) <= record["changes"].keys(), "失败须关联原停修根因")
    return set(roots)


def _continuation(interim, record, used):
    require(isinstance(interim, list), "中间批次必须按时间排序")
    failed_once = set()
    for row in interim:
        extra = "".join(" "+k for k in ("finding","failed_roots") if k in row)
        _shape(row, "holdout next_began"+extra)
        request = row["holdout"]
        outcome = holdout(request)
        details = request["data"]
        require(request["action"] == "reveal", "中间批次须保留揭晓")
        _new_suite(request, used)
        if outcome["ready"]:
            _interim_finding(row, outcome["version"], details["frozen"]["time"])
        require(outcome["ready"] or outcome["failed"], "独立测试仅缺证，须先补足再判断修复")
        roots = _batch_roots(row, outcome, record)
        require(not roots & failed_once, "同一根因两批失败须再次停修")
        failed_once.update(roots)
        seal, frozen, reveal = (details[k] for k in ("sealed", "frozen", "reveal"))
        commit = seal["commit"]
        require(commit["project"] == record["project"] and commit["baseline"] == record["baseline"],
                "中间批次的项目或基准不连续")
        require(frozen["repair"] and _moment(seal["time"]) < _moment(record["began"]) < _moment(frozen["time"]),
                "中间批次未按先封存再修复执行")
        require(_moment(reveal["time"]) < _moment(row["next_began"]), "揭晓后才能开始下一批")
        record = dict(record, baseline=outcome["version"], began=row["next_began"])
    return record


def restart(data):
    fields = "prior restart candidate holdouts coverage"
    _shape(data, fields + (" interim" if "interim" in data else ""))
    baseline = _restart(data["restart"], data["prior"])
    reviewed, version = _reviewed(data["candidate"], data["restart"], baseline)
    used = dict(files=set(), cases=set())
    record = _continuation(data.get("interim", []), data["restart"], used)
    pending = _sealed(data["holdouts"], record, version, _moment(data["candidate"]["reviews"][0]["time"]), used)
    inventory = coverage(data["coverage"])
    require(inventory["version"] == version, "入口证据版本不一致")
    require(data["restart"]["changes"].keys() <= data["coverage"]["rules"].keys(), "入口表漏掉停修根因")
    done = reviewed["state"] == "稳定收敛" and inventory["ready"] and not pending
    return dict(previous_stop=baseline["stop"], review=reviewed, version=version,
                coverage=inventory, pending_holdouts=pending, ready=done, executed=False)
