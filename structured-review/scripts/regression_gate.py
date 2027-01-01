"""把历史测试接入当前台账和收敛记录。"""
from history_check import _plan, reconcile
from snapshot import require


def regression_gate(row, version, prior=None):
    """清单按轮续接。单独报告未测，禁止用计划外的通过抵扣计划内的缺口。"""
    prior = prior or {}
    if "regression" not in row and not prior:
        return None
    data = row.get("regression", dict(version=version, expected=[], after={}))
    require(isinstance(data, dict) and set(data) == {"version","expected","after"},
            "regression 需要 version、expected、after")
    require(data["version"] == version, "历史测试未绑定本版")
    before = prior.get("after", {})
    keys = data["expected"]
    _plan(keys, before, data["after"])
    expected = list(dict.fromkeys([*prior.get("expected", []), *keys]))
    require(expected, "历史清单不能为空")
    result = reconcile(expected, before, data["after"])
    # 本批额外失败和缺测从下一轮开始必查，不要求重跑无关的额外成功项。
    carry = list(dict.fromkeys([*expected, *result["failed"], *result["pending"]]))
    return dict(result, version=version, expected=carry, after=dict(data["after"]))


def bind_issues(req, prior, gate, issues):
    """缺陷与测试可以多对多，复发线索需核实后再重开。"""
    additions = req.get("test_links", {})
    links = dict(prior.get("test_links", {}))
    known = {i["id"]: i for i in issues}
    require(isinstance(additions, dict) and additions.keys() <= known.keys(), "测试关联的缺陷不存在")
    if not links and not additions:
        return
    require(gate, "关联测试须提交 regression 清单")
    for key, ids in additions.items():
        require(isinstance(ids,list) and ids and all(isinstance(i,str) for i in ids), "测试编号须为非空数组")
        require(set(ids) <= set(gate["expected"]), "关联用例不在历史清单中")
        links[key] = sorted(set(links.get(key, [])) | set(ids))
    gate["test_links"] = links
    gate["recheck"] = _check_closures(links, known, req, gate)


def _check_closures(links, known, req, gate):
    verified = {e["id"] for e in req.get("events", []) if e["action"] == "verified"}
    blocked = set(gate["failed"] + gate["pending"])
    recheck = {}
    for key, ids in links.items():
        affected = blocked.intersection(ids)
        require(not affected or key not in verified, key + " 关联测试失败或缺测，禁止验证关闭")
        if affected and known[key]["state"] == "closed":
            recheck[key] = sorted(affected)
    return recheck
