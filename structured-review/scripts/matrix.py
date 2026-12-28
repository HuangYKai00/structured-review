"""按业务条件生成组合、可达序列和语义变体。只生成计划，不执行用户代码。"""
from itertools import combinations, product
from math import prod
from string import Template

from convergence import _fact, _names
from snapshot import require


def _axes(values):
    require(isinstance(values, dict) and 0 < len(values) <= 12, "需要 1 至 12 个维度")
    _names(list(values))
    for choices in values.values():
        require(_names(choices), "每维须有选项")
    require(prod(map(len, values.values())) <= 65536, "原始组合超过 65536，请按业务规则拆分")
    return values


def _exclusions(rows, axes):
    require(isinstance(rows, list), "排除项须为数组")
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"when", "why"}, "排除项须含条件和依据")
        match = row["when"]
        require(isinstance(match, dict) and match and _fact(row["why"]), "缺排除条件或依据")
        require(all(k in axes and v in axes[k] for k,v in match.items()), "排除值不在维度内")
    return [r["when"].items() for r in rows]


def _selected(axes, skip, strength):
    # 逆序裁剪冗余，已覆盖的每个有效 t 元组必须至少保留一个实例。
    import collections
    size = len(axes)
    require(strength == "all" or type(strength) is int and 1 <= strength <= size, "组合强度无效")
    order = size if strength == "all" else strength
    columns = list(combinations(range(size), order))
    require(len(columns)*prod(map(len,axes.values())) <= 500000, "组合规模过大，请拆分")
    counts, candidates = collections.Counter(), []
    for row in product(*axes.values()):
        values = dict(zip(axes, row))
        if any(rule <= values.items() for rule in skip):
            continue
        keys = [tuple((i,row[i]) for i in col) for col in columns]
        counts.update(keys)
        candidates.append((values,keys))
    require(candidates, "排除后没有有效组合")
    kept = _reduce(candidates, counts)
    return dict(rows=kept, legal=len(candidates), interactions=len(counts), strength=order)


def _reduce(rows, counts):
    kept = []
    for values, keys in reversed(rows):
        if all(counts[key]>1 for key in keys):
            counts.subtract(keys)
        else:
            kept.append(values)
    require(len(kept) <= 4096, "计划超过 4096 条，请拆组")
    return list(reversed(kept))


def _steps(flow):
    require(isinstance(flow, dict) and set(flow)=={"start","depth","edges"}, "流程须填 start depth edges")
    depth, edges = flow["depth"], flow["edges"]
    require(type(depth) is int and 1 <= depth <= 16 and _fact(flow["start"]), "路径深度或起点无效")
    require(isinstance(edges,list) and 0 < len(edges) <= 256, "需要 1 至 256 个转移")
    moves = {}
    for edge in edges:
        require(isinstance(edge,list) and len(edge)==4 and all(map(_fact,edge)), "转移须填前态、动作、后态和预期")
        state, action, target, expect = edge
        require(action not in moves.setdefault(state,{}), "同一状态同一动作需明确区分条件")
        moves[state][action]=(target,expect)
    return moves


def _paths(flow):
    moves = _steps(flow)
    queue = [(flow["start"], [])]
    paths, seen = [], set()
    for state, prefix in queue:
        if len(prefix) == flow["depth"]:
            continue
        for action, (target, expected) in moves.get(state,{}).items():
            seen.add((state,action))
            path = [*prefix, [state,action,target,expected]]
            paths.append(path)
            require(len(paths)<=4096, "序列超过 4096 条，缩短深度或拆组并记录范围")
            queue.append((target,path))
    return paths,[e for e in flow["edges"] if tuple(e[:2]) not in seen]


class _Template(Template):
    # 标准 Template 的默认标识符仅含 ASCII，业务字段名允许中文。
    idpattern = r"(?u:[^\W\d]\w*)"


def _render(pattern, axes, rows):
    require(_fact(pattern), "缺样本模板")
    t = _Template(pattern)
    require(t.is_valid() and set(t.get_identifiers()) == set(axes), "模板变量须覆盖所有维度")
    require(sum(len(v) for vs in axes.values() for v in vs)+len(pattern) <= 8192, "样本模板过长")
    return [t.substitute(row) for row in rows]


def matrix(data):
    require(isinstance(data,dict) and data.keys() <= {"rule","axes","exclude","strength","template","flow"},
            "仅支持 rule axes exclude strength template flow")
    require(_fact(data.get("rule")), "缺业务规则")
    axes = _axes(data.get("axes"))
    exclude = data.get("exclude",[])
    result = _selected(axes, _exclusions(exclude,axes), data.get("strength",min(2,len(axes))))
    result.update(rule=data["rule"],exclude=exclude,executed=False)
    if "template" in data:
        result["samples"] = _render(data["template"],axes,result["rows"])
    if "flow" in data:
        result["paths"],result["unreached"] = _paths(data["flow"])
    return result
