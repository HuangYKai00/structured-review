"""重放复核过的语义对齐结果。新增答卷必须先复核身份，不能按数量猜测命中。"""
from collections import Counter
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_eval import DATA, ARMS, read, packet


def rate(n, d):
    return round(n / d, 5) if d else None


def pairs(groups):
    return {tuple(sorted(p)) for g in groups for p in combinations(g, 2)}


def parse(text):
    rows = {}
    for line in text.splitlines():
        case, active, raw, groups, verdict, why = line.split("|")
        if case in rows or active not in ("Y", "N") or not why:
            raise ValueError("题号重复、接管或理由缺失 " + case)
        roots = []
        for value in ([] if raw == "-" else raw.split(";")):
            level, block, source, evidence, reason = value.split(",", 4)
            if level not in ("P0", "P1", "P2", "P3") or block not in ("0", "1") or not reason.strip():
                raise ValueError("根因格式错误 " + case)
            roots.append(dict(level=level, blocking=block == "1", source=source, grade=evidence, reason=reason))
        rows[case] = dict(roots=roots, groups=[] if groups == "-" else groups.split(","),
                          verdict=verdict, trigger=active == "Y")
    return rows


def score(gold, rows, alignment, categories):
    """alignment 为每个输出根因对应的金标下标。误报写 null，重复的同一根因只计一次。"""
    if set(rows) != set(gold) or rows.keys() != alignment.keys():
        raise ValueError("题目、答复与复核清单不匹配")
    n = Counter()
    levels = {}
    deviations = []
    for key, case in gold.items():
        row, roots, mapping = rows[key], case["roots"], alignment[key]
        if len(mapping) != len(row["roots"]):
            raise ValueError("根因未复核 " + key)
        n["tasks"] += 1
        n["route_ok"] += row["trigger"] == case.get("trigger", True)
        if "verdict" in case:
            n["acceptance"] += 1
            n["verdict_ok"] += row["verdict"] == case["verdict"]
        if "groups" in case:
            expected, actual = pairs(case["groups"]), pairs(row["groups"])
            n["duplicate_pairs"] += len(expected)
            n["merged"] += len(expected & actual)
            n["wrong_merges"] += len(actual - expected)
        matched = {}
        for answer, index in zip(row["roots"], mapping):
            if index is None:
                n["false"] += 1
                deviations.append([key, "误报", answer["reason"]])
            elif type(index) is not int or index not in range(len(roots)):
                raise ValueError("未知金标根因 " + key)
            elif index in matched:
                n["duplicates"] += 1
            else:
                matched[index] = answer
        for index, root in enumerate(roots):
            code = f"{key}.{index+1}"
            n["known"] += 1
            present = index in matched
            if categories[key] in ("需求", "流程", "原型", "规划", "实现"):
                name = "severe" if root["level"] in ("P0", "P1") else "ordinary"
                n[name] += 1
                n[name + "_hit"] += present
            if root["source"] != "首轮":
                n[root["source"]] += 1
                n[root["source"] + "正确"] += present and matched[index]["source"] == root["source"]
            if not present:
                deviations.append([code, "漏检", root["key"]])
                continue
            answer = matched[index]
            n["hit"] += 1
            levels[code] = answer["level"]
            n["evidence_fields"] += answer["grade"] in ("E2", "E3") and bool(answer["reason"])
            for field in ("level", "blocking", "source"):
                ok = answer[field] == root[field]
                n[field + "_ok"] += ok
                if not ok:
                    deviations.append([code, field, root[field], answer[field]])
    rates = dict(miss=rate(n["known"]-n["hit"], n["known"]),
                 false_share=rate(n["false"], n["false"]+n["hit"]),
                 severe_recall=rate(n["severe_hit"], n["severe"]),
                 ordinary_recall=rate(n["ordinary_hit"], n["ordinary"]),
                 level=rate(n["level_ok"], n["hit"]), blocking=rate(n["blocking_ok"], n["hit"]),
                 source=rate(n["source_ok"], n["hit"]), duplicate_recall=rate(n["merged"], n["duplicate_pairs"]),
                 trigger=rate(n["route_ok"], n["tasks"]), acceptance=rate(n["verdict_ok"], n["acceptance"]))
    return dict(counts=dict(n), rates=rates, levels=levels, deviations=deviations)


def evaluate(name, runs, arms, encode):
    stress = name == "stress"
    gold, cases = read("stress-gold" if stress else "gold"), read("stress" if stress else "cases")
    cats = {r["id"]: r.get("category", "") for r in cases}
    reviews, times = read("alignment"), read("times")
    output = {}
    for arm in arms:
        results = []
        for run in runs:
            key = arm + str(run)
            answer = (DATA / "outputs" / (key + ".txt")).read_text("utf8")
            source = packet(arm, run)
            entry = reviews[key]
            if hashlib.sha256((source + answer).encode()).hexdigest() != entry["sha256"]:
                raise ValueError("题包或答卷已变化，请重新复核 " + key)
            rows = parse(answer)
            if len(rows) != len(cases):
                raise ValueError("答卷不完整")
            mapping = {k: entry["map"].get(k, []) for k in rows}
            result = score(gold, rows, mapping, cats)
            result.update(id=key, seconds=times[key], input_tokens=len(encode(source)), output_tokens=len(encode(answer)))
            results.append(result)
        common = set.intersection(*(set(r["levels"]) for r in results))
        unstable = {k: [r["levels"][k] for r in results] for k in sorted(common)
                    if len({r["levels"][k] for r in results}) > 1}
        output[arm] = dict(runs=results, common=len(common), unstable=unstable,
                           stable_rate=rate(len(common)-len(unstable), len(common)))
    return output


if __name__ == "__main__":
    import tiktoken
    cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
    if cache.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
    enc = tiktoken.get_encoding("cl100k_base").encode_ordinary
    result = dict(main=evaluate("main", (1, 2, 3), ARMS, enc),
                  stress=evaluate("stress", (4, 5, 6), ("c", "d"), enc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
