"""汇总指定项目的发布证据，只读，不执行同步。"""
from convergence import _fact, _names, _shape
from restart import restart
from snapshot import require


def _known(register, version):
    _shape(register, "required observations")
    required = _names(register["required"])
    observations = register["observations"]
    require(isinstance(observations, dict) and observations.keys() <= required, "存在未知遗留项")
    pending, failed = required - observations.keys(), []
    for key, row in observations.items():
        _shape(row, "version status evidence")
        require(row["version"] == version and _fact(row["evidence"]), "遗留项须用当前候选的实际证据")
        require(row["status"] in ("pass", "fail", "pending"), "未知遗留项裁决")
        if row["status"] == "pending":
            pending.add(key)
        if row["status"] == "fail":
            failed.append(key)
    return sorted(pending), sorted(failed)


def _project(name, entry):
    _shape(entry, "request register")
    request = entry["request"]
    result = restart(request)
    require(request["restart"]["project"] == name, "不得把一个项目的证据用于另一个项目")
    pending, failed = _known(entry["register"], result["version"])
    return dict(result, remaining=failed, unverified=pending,
                ready=result["ready"] and not (pending or failed))


def release_review(data):
    _shape(data, "version projects package evidence")
    expected = _names(data["projects"])
    require(expected and _fact(data["version"]), "缺少明确的版本和发布项目")
    package = data["package"]
    _shape(package, "version status evidence")
    require(package["version"] == data["version"] and _fact(package["evidence"]), "技能包版本或验证证据缺失")
    require(package["status"] in ("pass", "fail", "pending"), "未知技能包核验结果")
    submissions = data["evidence"]
    require(isinstance(submissions, dict) and submissions.keys() <= expected, "含未列入发布范围的项目")
    verified = {name: _project(name, entry) for name, entry in submissions.items()}
    waiting = sorted(expected - verified.keys())
    blockers = sorted(name for name, entry in verified.items() if not entry["ready"])
    return dict(version=data["version"], package=package["status"], projects=verified,
                waiting=waiting, blocked=blockers,
                ready=package["status"] == "pass" and not (waiting or blockers), executed=False)
