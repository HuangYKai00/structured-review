"""用本地分词表复核 T46–T51 的冻结结果。仅开发环境使用。"""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import complexity
import context_cost as cost
import eval_v21 as trial
import evidence_v21
import measure_v203 as previous
import model_v21
import replay_v21 as legacy

TOOLS = Path(__file__).resolve().parent


def same(actual, expected, label):
    if actual != expected:
        raise ValueError(label + " 发生变化，需重新核对")


def check_history():
    baseline = legacy.load("baseline")["ledger"]
    same({name for _, name in cost.SAMPLES}, set(baseline), "台账清单")
    count = 0
    for version, case in cost.SAMPLES:
        for label, expected in baseline[case].items():
            command, *more = label.split()
            args = ["F-001"] if command == "issue" else more
            text = cost.cli(cost.FIXTURES/version, command, case, *args)
            previous.verify(text, expected, f"{case} {label}", version="2.0.3")
            count += 1
    return count


def check_scores(encode):
    totals = {}
    for pilot, prefix, arms in [(True, "", "pqrs"), (False, "final/", "pqtu")]:
        scores = {a: legacy.evaluate(a, encode) for a in arms}
        same(scores, legacy.load(prefix+"scores"), "固定题质量及收发")
        runs = trial.evaluate(lambda s:len(encode(s)), pilot)
        same(runs, legacy.load("pilot-result" if pilot else "final/result"), "分组质量与成本")
        totals["pilot" if pilot else "final"] = {k:b["summary"]["correct"] for k,b in runs.items()}
    return totals


def verify():
    encode = legacy.encoder()
    cost.ENC = cost.tiktoken.get_encoding("cl100k_base")
    for name, current in [("context",cost.collect()), ("complexity",complexity.measure())]:
        expected = json.loads((TOOLS/(name+"-v2.1.0.json")).read_text("utf8"))
        same(current, expected, name)
    same(previous.benchmark(), legacy.old.read("costs"), "原有 12 模型及示例")
    same(model_v21.run(cost.SKILL / "scripts/review.py"), legacy.load("paths"), "新模型路径")
    return dict(history_outputs=check_history(), quality=check_scores(encode), evidence=evidence_v21.status())


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
