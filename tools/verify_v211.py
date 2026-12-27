"""核对 T53–T55 的真实 CLI 输出、旧题与新答卷、场景分词及函数复杂度。"""
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import complexity
import context_cost as cost
import eval_v211 as current
import model_v21
import trace_v21
import verify_v21 as old
from verify_v21 import same


def check_history():
    count = old.check_history()
    for name, outputs in current.load("baseline")["ledger"].items():
        for label, expected in outputs.items():
            command, *args = label.split()
            text = cost.cli(cost.FIXTURES / "v2.1.0/project", command, name,
                            *(["F-001"] if command == "issue" else args))
            old.previous.verify(text, expected, label, version="2.1.0")
            count += 1
    return count


def capture():
    cost.ENC = cost.tiktoken.get_encoding("cl100k_base")
    context = cost.collect()
    before = json.loads((TOOLS / "context-v2.1.0.json").read_bytes())
    same(context["records"], before["records"], "十组历史台账和三十项样本")
    for label, limit in cost.CAPS.items():
        if context["routes"][label]["tokens"] > limit:
            raise ValueError(label + " 超出场景预算")
    operations = trace_v21.run()
    same(operations, dict(old.legacy.load("final/operations"), scripts=operations["scripts"]), "21 项操作")
    return {TOOLS / "context-v2.1.1.json": context,
            TOOLS / "complexity-v2.1.1.json": complexity.measure(),
            current.DATA / "operations.json": operations}


def verify():
    current.prior.encoder()
    for path, result in capture().items():
        same(result, json.loads(path.read_bytes()), path.name)
    same(current.resources(), current.load("v2.1.1"), "题包资料")
    return historical()


def historical():
    """重放旧输出和试卷，不把新版元数据误认作旧版资料。"""
    encode = current.prior.encoder()
    cost.ENC = cost.tiktoken.get_encoding("cl100k_base")
    same(old.previous.benchmark(), old.legacy.old.read("costs"), "12 个原模型和示例")
    same(model_v21.run(cost.SKILL / "scripts/review.py"), old.legacy.load("paths"), "六个流程路径")
    scores = {a: current.evaluate(a, encode) for a in "tuvw"}
    same(scores, current.load("scores"), "固定集两版逐轮结果")
    return dict(history_outputs=check_history(), prior_replay=old.check_scores(encode),
                evidence=old.evidence_v21.status(),
                rounds={a: [row["counts"]["hit"] for row in scores[a]["runs"]] for a in scores})


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
