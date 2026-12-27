"""以相同 UTF-16 计数规则核对每个随包资源，同时列出冻结的实际分词量。"""
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPS = {"台账":12200, "建模":9800, "报告":3500, "命令":2900, "自检与样例":2100, "其他":2500}


def group(path):
    name = path.stem
    if path.parts[0] in ("evals","tests"):
        return "自检与样例"
    if name in ("review","review_args"):
        return "命令"
    if name in ("report","visuals","dashboard"):
        return "报告"
    if path.parts[0] != "scripts":
        return "其他"
    if name.startswith(("path","model")) or name in ("insights","source_model"):
        return "建模"
    return "台账"


def measure(skill, version):
    actual = json.loads((ROOT/"tools"/f"context-v{version}.json").read_bytes())["files"]
    bins, costs = Counter(), {}
    for f in sorted(skill.rglob("*")):
        if not f.is_file() or f.name == "SKILL.md" or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(skill)
        value = (len(f.read_text("utf8").encode("utf-16-le"))+7)//8
        bins[group(rel)] += value
        costs[rel.as_posix()] = value
    if set(costs) != set(actual)-{"SKILL.md"}:
        raise ValueError("整包文件清单不一致")
    return dict(deferred=sum(bins.values()), cl100k=sum(actual.values()), groups=dict(bins),
                excess={k:v-CAPS[k] for k,v in bins.items() if v>CAPS[k]}, files=costs)


if __name__ == "__main__":
    print(json.dumps(measure(ROOT/"structured-review","2.3.0"),ensure_ascii=False,indent=2))
