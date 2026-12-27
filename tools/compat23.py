"""T79 跨版只读复验。每组使用独立临时副本，续写不进入原件。"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
DATA = ROOT / "tests/v23eval"
FIXTURES = ROOT / "tests/fixtures"
CLI = ROOT / "structured-review/scripts/review.py"
COMMANDS = {"show", "summary", "report", "report --blocking", "patterns", "retrospective", "scan", "issue"}
EXTRA = {"receipt", "receipt --since 1", "receipt --since 2"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def inventory(root):
    return {p.relative_to(root): (sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


def only_new(before, after, key):
    require(key not in before and key in after and after == {**before, key: after[key]},
            "追加未成功或改动了存量文件")


def check_output(text, expected, label, count):
    tokens, checksum = expected
    require(sha256(text.encode()).hexdigest() == checksum, label + " 输出已变")
    if count is not None:
        require(count(text) == tokens, label + " 分词数量已变")


def cli(root, action, case, *flags, data=None):
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", CLI, action, case, *flags],
                          cwd=root, input=json.dumps(data) if data else None,
                          encoding="utf8", capture_output=True, timeout=30)
    require(proc.returncode == 0, f"{case} {action} {proc.returncode} {proc.stderr}")
    return proc.stdout


def append(root, case, previous, scan):
    # 唯一被用户停止的历史样本只允许在隔离副本中显式重启合成周期。
    req = dict(previous["request"], phase="acceptance", revision=previous["revision"],
               token=scan["token"], findings=[], events=[])
    if previous["stop"]:
        require(case == "stopped", "意外的停止条件")
        req.update(phase="initial", restart_authorization="测试副本内授权一次兼容性复验", first_only=True)
    row = json.loads(cli(root, "record", case, "-", data=req))
    revision = previous["revision"] + 1
    key = Path("reviews") / case / f"R{revision:06d}.json"
    serialized = json.dumps(previous, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    require(row["previous"] == sha256(serialized).hexdigest() and row["revision"] == revision,
            case + " 链接错误")
    require(row["request"] == req and row["issues"] == previous["issues"], case + " 存量问题变化")
    require(row == json.loads(cli(root, "show", case)) == json.loads((root / key).read_bytes()),
            case + " 回读不一致")
    return key, dict(phase=row["phase"], revision=revision, verdict=row["verdict"])


def run_case(sample, count):
    source, case, legacy, extra = sample
    with TemporaryDirectory(prefix="跨版 验证 ") as folder:
        root = Path(folder) / "project"
        shutil.copytree(source, root)
        before = inventory(root)
        results = {}
        for label, expected in {**legacy, **extra}.items():
            action, *args = label.split()
            text = cli(root, action, case, *(["F-001"] if action == "issue" else args))
            check_output(text, expected, f"{case} {label}", count)
            if action in ("show", "scan"):
                results[action] = json.loads(text)
        require(before == inventory(root), case + " 查询改动了文件")
        key, summary = append(root, case, results["show"], results["scan"])
        only_new(before, inventory(root), key)
        return case, summary


def samples():
    # 与 verify_v22.ledger 共用各代原生基线，在副本中独立回放以定位出错台账。
    markers = {m.parent.name: m.parents[2] for m in FIXTURES.rglob(".structured-review-v1")}
    for version in ("21", "211", "212", "213", "22", "23"):
        base = json.loads((ROOT / f"tests/v{version}eval/baseline.json").read_bytes())
        if version == "23":
            release = json.loads((ROOT / "tests/v22eval/release.json").read_bytes())
            require(base["sha256"] == release["sources"]["workspace"]["sha256"], "V2.2.0 来源变化")
        for case, legacy in base["ledger"].items():
            extra = base.get("extra", {}).get(case, {})
            require(legacy.keys() == COMMANDS, case + " 历史命令集变化")
            require(extra.keys() == (EXTRA if case == "sourceprint" else set()), case + " 增量命令集变化")
            yield markers.pop(case), case, legacy, extra
    require(not markers, "存在未覆盖的样本")


def replay(count=None):
    from evidence_v21 import status
    before = inventory(FIXTURES)
    groups = list(samples())
    require(len(groups) == 15, "跨版台账组数不符")
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            cases = dict(pool.map(lambda group: run_case(group, count), groups))
    finally:
        require(inventory(FIXTURES) == before, "冻结样本已改变")
    return dict(groups=len(groups), history=sum(len(g[2]) for g in groups),
                extra=sum(len(g[3]) for g in groups), appended=len(cases), cases=cases, evidence=status())


def verify():
    from replay_v21 import encoder
    encode = encoder()
    result = replay(lambda text: len(encode(text)))
    require(result == json.loads((DATA / "compat.json").read_bytes()), "兼容基线发生变化")
    return result


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
