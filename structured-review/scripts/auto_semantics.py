"""根据输入字段及源码提示选择语义。仅产生数据，禁止自动解释标签。"""
import re


def semantic_values(kind):
    """非 JSON 语义仅传符号给主动选择该语义的适配器。"""
    options={"identity":["same","copy","equal","nonreflexive"],
             "sequence":["once","twice","reversed","retry"],
             "numeric":["int","float","bool","negative_zero","nan"],
             "representation":["text","bytes","subclass","proxy"]}
    return options[kind]


def infer(seeds, source, manual):
    keys = seeds[0]
    hints = {
        "identity": r"\bis\s+(?!None)|\bid\(|\bidentity\b|身份|同一对象",
        "sequence": r"\b(?:retry|cache|state|append|reset|flush|update)\b|重试|状态",
        "numeric": r"\b(?:float|isnan|isfinite|round|decimal|int)\b|数值|浮点",
        "representation": r"\b(?:encode|decode|bytes|str|isinstance)\b|编码|表示"}
    auto, missing = {}, []
    for family, pattern in hints.items():
        if family in manual.values():
            continue
        if family in keys and keys[family] in semantic_values(family):
            auto[family] = family
        elif re.search(pattern,source[:100000],re.I):
            if keys.get("mode") in semantic_values(family):
                auto["mode"] = family
            else:
                missing.append(family)
    return auto, missing


def positions(seeds):
    """从真实字符串中的前缀标记拆出左右边界，分别挑战空白和行尾。"""
    for seed in seeds[:16]:
        for field,value in seed.items():
            if type(value) is not str:
                continue
            match = re.match(r"[ \t]*([^\w\s]{1,16})[ \t]+", value)
            if match:
                for i in (match.end(),match.start(1)):
                    yield {**seed,field:value[:i]+"  "+value[i:]}, [field]
            if "\n" in value:
                for sep in ("\r\n","\n","\t\n"):
                    yield {**seed,field:value.replace("\r\n","\n").replace("\n",sep)},[field]


def triggered(spec, source):
    if "samples" not in spec:
        return dict(active={}, unsupported=[])
    seeds = spec["samples"][:spec["seed_count"]]
    auto, missing = infer(seeds,source,{})
    active = {}
    for field,family in auto.items():
        values = semantic_values(family)
        seen = [v for v in values if any(c.get(field)==v for c in spec["samples"])]
        active[field] = dict(family=family, modes=seen)
        if len(seen)<2:
            missing.append(family)
    return dict(active=active, unsupported=missing)
