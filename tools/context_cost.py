"""开发用静态分词与 CLI 输出对照。仅此工具需要本地 tiktoken，技能运行无需额外依赖。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import tiktoken

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "structured-review"
FIXTURES = ROOT / "tests/fixtures"
SAMPLES = (("v1.0", "stopped"), ("v1.0", "legacy"), ("v1.0.1", "mixed"), ("v1.0.2", "retry"),
           ("v1.0.3", "archive"), ("v1.1", "calibrated"), ("v2.0", "restored"), ("v2.0.1", "proven"),
           ("v2.0.2", "trace"), ("v2.0.3", "linked"))
# 相同任务按既定加载策略配对；原版记录查询和写入共用整份指南。
ROUTES = {
    "文字首审": "",
    "快速流程": "c/workflow",
    "标准流程（需反证和归并）": "c/workflow r/evidence-policy r/deduplication",
    "深度原型与流程（含裁决）": ("c/prototype c/workflow r/review-protocol r/frontload r/rule-coverage r/holdout r/root-redesign r/confirmation-and-recovery r/convergence r/evidence-policy "
                              "r/deduplication r/stop-conditions r/acceptance"),
    "独立验收": "c/acceptance r/acceptance",
    "复审流程（临时）": ("c/workflow c/regression r/incremental-review r/evidence-policy "
                       "r/deduplication r/stop-conditions"),
}
ROUTES["复审流程（查台账）"] = ROUTES["复审流程（临时）"] + " r/persistence"
ROUTES["复审流程（含事件写入）"] = ROUTES["复审流程（查台账）"] + " t/round"
for label, name in (("需求", "requirements"), ("规划", "planning"), ("原型", "prototype"), ("实现", "implementation")):
    ROUTES[label + "首审（定级）"] = f"c/{name} r/evidence-policy"
ROUTES["方法对照题组（跨对象，各资源只读一次）"] = (
    "c/requirements c/planning c/prototype c/workflow c/implementation c/regression c/acceptance "
    "r/review-protocol r/frontload r/rule-coverage r/holdout r/root-redesign r/confirmation-and-recovery r/convergence r/evidence-policy r/deduplication r/incremental-review r/stop-conditions r/acceptance")
STANDARD = "标准流程（需反证和归并）"
ROUTES["已有模型核对路径"] = ROUTES[STANDARD] + " r/modeling"
ROUTES["从原文提取并核对路径"] = ROUTES[STANDARD] + " r/extract r/modeling"
ROUTES["仅复盘漏检与复发"] = "r/persistence"
ROUTES["查询并导出报告"] = "r/persistence r/retrospective"
# V2.8 标准和深度审查会读取同类路径指南，按实际加载计入成本。
for label in ROUTES:
    if label == STANDARD or label.startswith(("深度原型", "复审流程", "方法对照")) or "首审（定级）" in label:
        ROUTES[label] += " r/sweep"
CAPS = {"文字首审":1150, STANDARD:1900, "深度原型与流程（含裁决）":3200}
FOLDERS = {"c": "checklists", "r": "references", "t": "templates"}


def count(text):
    return len(ENC.encode_ordinary(text))


def cli(folder, command, case, *args, data=None):
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/review.py"), command, case, *args],
        cwd=folder, capture_output=True, encoding="utf8", check=True,
        input=json.dumps(data, ensure_ascii=False) if data else None,
    ).stdout


def measure(folder, case):
    full = cli(folder, "show", case)
    row = {"sha256": hashlib.sha256(full.encode()).hexdigest(), "show": count(full)}
    row["summary"] = count(cli(folder, "summary", case))
    row["summary+issue"] = row["summary"] + count(cli(folder, "issue", case, "F-001"))
    row["report_sha256"] = hashlib.sha256(cli(folder, "report", case).encode()).hexdigest()
    return row


def large_sample(folder):
    # 固定样本、快照及时间。只在临时目录生成 30 个问题，使用当前版本原生 record。
    fixture = FIXTURES / "v1.0.1"
    first = json.loads((fixture / "reviews/mixed/R000001.json").read_text("utf8"))
    req = first["request"]
    for name in req["paths"]:
        shutil.copyfile(FIXTURES / "v1.0" / name, folder / name)
    req["checks"] = [dict(req["checks"][0], id=f"AC{i}") for i in range(1, 31)]
    req["findings"] = [dict(req["findings"][0], requirement=f"FR-{i}", node=f"error-{i}",
                            check_ids=[f"AC{i}"]) for i in range(1, 31)]
    item = json.loads(cli(folder, "record", "large", "-", data=req))
    item["time"] = first["time"]
    item.pop("checksum")
    payload = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    item["checksum"] = hashlib.sha256(payload.encode()).hexdigest()
    (folder / "reviews/large/R000001.json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf8")


def collect():
    files = {p.relative_to(SKILL).as_posix(): count(p.read_text("utf8"))
             for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    routes = {}
    for label, keys in ROUTES.items():
        if "写入" in label:
            keys += " r/record-schema r/record-events"
        names = ["SKILL.md"]
        for key in keys.split():
            kind, name = key.split("/")
            names.append(f"{FOLDERS[kind]}/{name}." + ("json" if kind == "t" else "md"))
        routes[label] = {"tokens": sum(files[name] for name in names), "files": names}
    records = {case: measure(FIXTURES / version, case) for version, case in SAMPLES}
    with TemporaryDirectory() as tmp:
        large_sample(Path(tmp))
        records["large"] = measure(Path(tmp), "large")
    return {"encoding": ENC.name, "files": files, "routes": routes, "records": records}


def baseline(base):
    before = json.loads(base.read_text("utf8"))
    if base.stem == "context-v2.0.3":
        extra = json.loads((ROOT / "tests/v21eval/baseline.json").read_text("utf8"))
        before["records"]["linked"] = extra["linked"]
    if base.stem == "context-v2.0.1":
        records = json.loads(base.with_name("records-v2.0.1.json").read_text("utf8"))
        assert all(records[k] == v for k, v in before["records"].items())
        before["records"] = records
    if base.stem == "context-v2.0.2":
        extra = json.loads((ROOT / "tests/v203eval/baseline.json").read_text("utf8"))
        before["records"]["trace"] = extra["trace"]
        # 按原入口重建旧版未分列的场景。漏检分析原需查询与建模，提取与路径共用一份指南。
        for label, route, refs in [
                ("已有模型核对路径", STANDARD, ["modeling"]),
                ("从原文提取并核对路径", STANDARD, ["modeling"]),
                ("仅复盘漏检与复发", "文字首审", ["persistence","modeling"]),
                ("查询并导出报告", "文字首审", ["persistence","retrospective"])]:
            names = before["routes"][route]["files"] + [f"references/{n}.md" for n in refs]
            before["routes"][label] = dict(tokens=sum(before["files"][f] for f in names), files=names)
    return before


def compare(base):
    before = baseline(base)
    after = collect()
    assert before["encoding"] == after["encoding"]
    print(base.stem, "基线 / 当前 / 增减")
    for label, previous in before["routes"].items():
        row = after["routes"][label]
        old = previous["tokens"]
        print(label, old, row["tokens"], f'{(row["tokens"]/old-1):+.1%}')
    print("台账：样本 / 完整 / 摘要 / 摘要降幅 / 摘要加 F-001 / 两次查询降幅")
    for case, previous in before["records"].items():
        row = after["records"][case]
        for key, expected in previous.items():
            assert expected == row[key], f"{case} 的 {key} 已变化"
        print(case, row["show"], row["summary"], f'{1 - row["summary"]/row["show"]:.1%}',
              row["summary+issue"], f'{1 - row["summary+issue"]/row["show"]:.1%}')
    print("所有文件分词合计（非单次调用）", sum(before["files"].values()), sum(after["files"].values()))
    for name in ("project-rules", "retrospective", "modeling"):
        print("按需增量", name, after["files"][f"references/{name}.md"])
    example = "tests/v2eval/example.md"
    full = cli(ROOT, "paths", example)
    compact = cli(ROOT, "paths", example, "--compact")
    print("示例路径完整 / 精简", count(full), count(compact), f"{1-count(compact)/count(full):.1%}")
    print("标准流程含建模指南", after["routes"]["标准流程（需反证和归并）"]["tokens"]
          + after["files"]["references/modeling.md"])
    for route, cap in CAPS.items():
        assert after["routes"][route]["tokens"] <= cap, route + " 超出计划预算"
    assert all(r["summary"] * 10 <= r["show"] * 3 for r in after["records"].values())


def review_cost():
    """对照题组一次输入七题。仅统计实际交付文本，不推测内部推理或工具封装。"""
    folder = ROOT / "tests/methods"
    cases = (folder / "cases.md").read_text("utf8")
    before = (folder / "instructions-v1.0.2.txt").read_text("utf8")
    keys = ROUTES["方法对照题组（跨对象，各资源只读一次）"].split()
    files = [SKILL / "SKILL.md"]
    for key in keys:
        kind, name = key.split("/")
        files.append(SKILL / FOLDERS[kind] / (name + ".md"))
    frozen = json.loads((ROOT / "tests/evaluation/v1.0.3.json").read_text("utf8"))
    package = "\n\n".join(frozen[p.relative_to(SKILL).as_posix()].strip() for p in files)
    current = "\n".join(l for l in package.splitlines() if not l.startswith(("  version:", "metadata:")))
    for group, instructions in [("k", before), ("q", current)]:
        inputs = count(instructions + "\n\n" + cases)
        answers = [count((folder / "outputs" / f"{group}{n}.md").read_text("utf8")) for n in (1, 2, 3)]
        print(group, "题包", inputs, "三轮答复", answers, "平均答复", round(sum(answers)/3, 1),
              "平均收发合计", round(inputs + sum(answers)/3, 1))


if __name__ == "__main__":
    cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
    if cache.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
    ENC = tiktoken.get_encoding("cl100k_base")
    parser = argparse.ArgumentParser()
    parser.add_argument("--vs", choices=["1.0.1", "1.0.2", "1.0.3", "1.1", "2.0", "2.0.1", "2.0.2", "2.0.3"],
                        default="2.0.3")
    parser.add_argument("--freeze-102", action="store_true")
    parser.add_argument("--answers", action="store_true", help="附加七题对照文本成本")
    args = parser.parse_args()
    if args.freeze_102:
        if 'version: "1.0.2"' not in (SKILL / "SKILL.md").read_text("utf8"):
            sys.exit("仅允许用 V1.0.2 源码采集基线")
        payload = json.dumps(collect(), ensure_ascii=False, indent=2) + "\n"
        with Path(__file__).with_name("context-v1.0.2.json").open("x", encoding="utf8", newline="\n") as fp:
            fp.write(payload)
    else:
        compare(Path(__file__).with_name(f"context-v{args.vs}.json"))
        if args.answers:
            review_cost()
