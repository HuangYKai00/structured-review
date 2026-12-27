"""仅回放 V2.1.2 原题、三轮独立提取与 V2.1.3 同配置路径。"""
import json
from pathlib import Path
import re
import subprocess
import sys


def collect():
    """把历史工具的导入及路径更改限定在独立解释器。"""
    cmd = [sys.executable, "-B", "-I", "-S", "-X", "utf8", str(Path(__file__).resolve())]
    result = subprocess.run(cmd, capture_output=True, encoding="utf8", timeout=45)
    if result.returncode:
        raise ValueError(f"文本对照失败 ({result.returncode}) {result.stderr}")
    return json.loads(result.stdout)


def _plans(model, rule):
    from paths import generate_paths

    # 目标与观察变量来自公开规则。禁值仅用于生成后的回放评分。
    target, flags = re.search("禁例([A-Z]):([a-z01]+)", rule).groups()
    opts = dict(target=target, observe=list(flags[::2]))
    return {mode + str(n): generate_paths(model, max_steps=n, **params)
            for mode, params in (("default", {}), ("target", opts)) for n in (12, 24)}


def _score(plan, label):
    from cases_v212 import replay

    chains = [p["edges"] for p in plan["paths"]]
    length = len(label["shortest"] or "")
    visible = None if not length else any(replay(label, "".join(chain[:i+1]))
                                          for chain in chains for i, e in enumerate(chain) if e == label["target"])
    shortest = bool(length) and any(replay(label, "".join(c[:length])) for c in chains)
    return dict(visible=visible, shortest=shortest, paths=len(chains), stopped=plan["stopped"])


def _verify(folder, cases, models, plans, counts):
    from model_v212 import split_lines, answer, convert, digest
    from packet_v212 import read
    from path_pack import pack_paths
    from snapshot import require

    for n in "123":
        lines = split_lines(answer("x" + n, folder), cases)
        stored = read("paths/" + n, folder)
        require(cases.keys() == lines.keys() == stored.keys(), f"第 {n} 轮题号错配")
        for k, case in cases.items():
            _, start, raw = lines[k].split("|")
            manual = convert(start, raw, case["source"])
            tag = f"{k} 第 {n} 轮"
            require(models[k] == manual, tag + " 模型变化")
            require(digest(models[k]) == stored[k]["model_hash"], tag + " 指纹变化")
            packed = pack_paths(models[k], plans[k]["default12"])
            require(packed == stored[k]["packed"], tag + " 存档路径变化")
            require(plans[k] == _plans(manual, case["rule"]), tag + " 路径变化")
            for name in ("models", "fingerprints", "archived_plans"):
                counts[name] += 1
            counts["matched_plans"] += len(plans[k])


def _summary(rows):
    return dict(visible=sum(bool(row["visible"]) for row in rows),
                shortest=sum(row["shortest"] for row in rows),
                paths=sum(row["paths"] for row in rows),
                truncated=sum(bool(row["stopped"]) for row in rows))


def _group(folder, group):
    from collections import Counter
    from packet_v212 import DATA, read
    from snapshot import require
    from source_model import parse_source

    cases = {c["id"]: c for c in read("cases", folder) if c["kind"] == "流程"}
    models = {k: parse_source(c["source"]) for k, c in cases.items()}
    plans = {k: _plans(m, cases[k]["rule"]) for k, m in models.items()}
    counts = Counter(cases=len(cases), edges=sum(len(m["edges"]) for m in models.values()))
    _verify(folder, cases, models, plans, counts)
    labels = read("labels/gold", folder)
    actual = {k: {mode: _score(p, labels[k]) for mode, p in variants.items()} for k, variants in plans.items()}
    require(actual == read("paths", DATA.parent / "v213eval")[group], group + " 与 V2.1.3 路径结果不符")
    counts["defects"] = sum(bool(labels[k]["shortest"]) for k in cases)
    report = dict(counts)
    for mode in next(iter(actual.values())):
        report[mode] = _summary([item[mode] for item in actual.values()])
    return report


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "tools"), str(root / "structured-review/scripts")]
    from packet_v212 import DATA
    print(json.dumps(dict(holdout=_group(DATA, "holdout"), stress=_group(DATA / "stress", "stress")), indent=2))
