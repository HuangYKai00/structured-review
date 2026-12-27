"""T64 只读汇总。按目标版本和项目代号分开统计开发观察与业务盲测。

每份文件限定同一范围、版本和入口。development 记录同一断言修复前后的观察，
metadata_version 是观察时的包头。blind 每个独立根因或无缺陷对照只记一次，
guide 和 modeled 是同一输入下仅指南与按需建模的首轮报告结果（报告问题为 true）。
truth 未复核时填 null，independent 为 false。完成独立复核后填写真假及凭据代号。
"""
import argparse
import json
from pathlib import Path
import re


DEFAULT = Path(__file__).resolve().parents[1] / "tests/v22eval/tracking.json"
VERSION = "2.2.0"
SCOPE = "structured-review"
SOURCES = ("workspace", "agents", "codex")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(row, keys):
    check(type(row) is dict and row.keys() == set(keys.split()), "缺少字段或含额外内容")


def slug(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value)


def unique(value, seen):
    check(slug(value) and value not in seen, "编号或证据无效、重复")
    seen.add(value)


def version(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value)


def validate_changes(rows, seen):
    tests = set()
    for row in rows:
        fields(row, "id metadata_version evidence before after")
        unique(row["id"], seen)
        check(version(row["metadata_version"]), "观察时的版本无效")
        test = row["evidence"]
        check(isinstance(test, str) and re.fullmatch(r"test_\w+\.\w+\.test_\w+", test)
              and test not in tests, "测试依据无效或重复")
        tests.add(test)
        for phase in ("before", "after"):
            stage = row[phase]
            fields(stage, "test_exit cli_exit signals")
            for key in ("test_exit", "cli_exit"):
                if key == "cli_exit" and stage[key] is None:
                    continue  # 静态依赖等项目观察不运行 CLI，不虚填成功。
                check(type(stage[key]) is int and stage[key] >= 0, "退出码无效")
            signals = stage["signals"]
            check(type(signals) is list and signals and all(map(slug, signals)), "需提供脱敏观察")
        check((row["before"]["cli_exit"] is None) == (row["after"]["cli_exit"] is None),
              "复测前后的命令口径不同")


def validate_blind(rows, seen):
    # 盲测只存脱敏凭据编号。独立复核须在原项目完成，工具不能证明来源真实。
    refs = set()
    for row in rows:
        fields(row, "id truth guide modeled independent truth_ref guide_ref modeled_ref")
        unique(row["id"], seen)
        for arm in ("guide", "modeled"):
            check(type(row[arm]) is bool, "缺少配对首轮判断")
            unique(row[arm + "_ref"], refs)
        if row["truth"] is None:
            check(row["truth_ref"] is None and row["independent"] is False, "待核对标记冲突")
        else:
            check(type(row["truth"]) is bool and row["independent"] is True, "真值缺少独立核对")
            unique(row["truth_ref"], refs)


def rates(rows, arm):
    tp = sum(row["truth"] and row[arm] for row in rows)
    fn = sum(row["truth"] and not row[arm] for row in rows)
    fp = sum(not row["truth"] and row[arm] for row in rows)
    tn = len(rows) - tp - fn - fp
    return dict(tp=tp, fn=fn, fp=fp, tn=tn,
                miss_rate=fn / (tp + fn) if tp + fn else None,
                false_positive_rate=fp / (fp + tn) if fp + tn else None,
                false_share=fp / (fp + tp) if fp + tp else None)


def summarize(data, *, scope=SCOPE, source="workspace", target=VERSION):
    fields(data, "scope source version development blind")
    check(slug(scope) and data["scope"] == scope, "项目范围不符")
    check(source in SOURCES and data["source"] == source, "入口不符")
    check(version(target) and data["version"] == target, "版本不符")
    check(type(data["development"]) is list and type(data["blind"]) is list, "记录必须是数组")
    seen = set()
    validate_changes(data["development"], seen)
    validate_blind(data["blind"], seen)
    rows = [r for r in data["blind"] if r["truth"] is not None]
    # 同一根因、同一轮次的两组均有判定才参与配对。收益以真实缺陷为分母。
    positives = [r for r in rows if r["truth"]]
    added = sum(r["modeled"] and not r["guide"] for r in positives)
    lost = sum(r["guide"] and not r["modeled"] for r in positives)
    gain = dict(added=added, lost=lost, positives=len(positives),
                recall_delta=(added - lost) / len(positives)) if positives else None
    return dict(scope=scope, version=target, source=source,
                development=len(data["development"]), blind=len(data["blind"]),
                verified=len(rows), guide=rates(rows, "guide"),
                modeled=rates(rows, "modeled"), gain=gain)


def distinct(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "JSON 字段重复")
    return obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--scope", default=SCOPE)
    parser.add_argument("--source", choices=SOURCES, default="workspace")
    parser.add_argument("--version", default=VERSION)
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_bytes(), object_pairs_hook=distinct)
        result = summarize(data, scope=args.scope, source=args.source, target=args.version)
    except OSError:
        parser.error("无法读取跟踪文件")
    except (ValueError, RecursionError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
