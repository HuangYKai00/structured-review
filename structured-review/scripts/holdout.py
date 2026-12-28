"""只读验证封存清单与揭晓记录。独立保管和真正的先后由实验记录证明。"""
import re
from datetime import datetime

from convergence import _fact, _names, _shape
from snapshot import digest, require


def _hash(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _moment(value):
    result = datetime.fromisoformat(value)
    require(result.utcoffset() is not None, "时间须含时区")
    return result


def _suite(data):
    _shape(data, "author project baseline nonce files cases")
    require(_fact(data["author"]) and _fact(data["project"]), "缺独立测试作者或项目")
    require(_hash(data["baseline"]) and _hash(data["nonce"]), "缺基准快照或随机封存盐")
    files, cases = data["files"], _names(data["cases"])
    require(isinstance(files, dict) and files and cases, "缺文件清单或检查项")
    require(all(_fact(k) and _hash(v) for k, v in files.items()), "缺实际测试文件摘要")
    return dict(project=data["project"], baseline=data["baseline"], author=data["author"],
                count=len(cases), digest=digest(data))


def _results(cases, values):
    require(isinstance(values, dict) and values.keys() <= cases, "结果含未知测试")
    failed, pending = [], cases - values.keys()
    for key, row in values.items():
        _shape(row, "status evidence")
        require(_fact(row["evidence"]) and row["status"] in ("pass", "fail", "pending"), "测试须有结果与依据")
        if row["status"] == "fail":
            failed.append(key)
        if row["status"] == "pending":
            pending.add(key)
    return sorted(failed), sorted(pending)


def _reveal(data):
    _shape(data, "sealed frozen reveal")
    seal, frozen, reveal = (data[k] for k in ("sealed", "frozen", "reveal"))
    _shape(seal, "commit time witness")
    _shape(frozen, "version time repair repairer")
    _shape(reveal, "suite version time runner results")
    commit = _suite(reveal["suite"])
    require(commit == seal["commit"], "揭晓清单与封存承诺不一致")
    require(_moment(seal["time"]) < _moment(frozen["time"]) < _moment(reveal["time"]), "须在修复前封存并在候选冻结后揭晓")
    require(all(_fact(s) for s in (seal["witness"], frozen["repairer"], reveal["runner"])), "缺封存或执行记录")
    require(frozen["repairer"] not in (commit["author"], reveal["runner"]), "独立作者和执行者不能是修复者")
    require(isinstance(frozen["repair"], bool) and _hash(frozen["version"]), "缺修复标记或候选快照")
    require(frozen["repair"] == (frozen["version"] != commit["baseline"]), "候选版本与修复记录不符")
    require(reveal["version"] == frozen["version"], "揭晓结果不属于冻结候选")
    failed, pending = _results(set(reveal["suite"]["cases"]), reveal["results"])
    return dict(version=frozen["version"], count=commit["count"], failed=failed,
                pending=pending, ready=not (failed or pending), executed=False)


def holdout(data):
    _shape(data, "action data")
    require(data["action"] in ("seal", "reveal"), "仅接受 seal 或 reveal")
    return _suite(data["data"]) if data["action"] == "seal" else _reveal(data["data"])
