"""固定模型、顺序和工作量上限，输出可复算的路径快照。仅用于开发。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "tests/v2eval/cases.json"


def pressure(kind):
    """目标线与旁路仅共享入口及终点。旁路可独立切换 18 个布尔量。"""
    flags = {f"bit{i}": False for i in range(18)}
    flags.update(ok=kind != "blocked", retry=False)
    edges = []

    def add(code, src, dst, module="旁路", **extra):
        edges.append({"id": code, "from": src, "to": dst, "action": code, "modules": [module],
                      "requirements": ["R1"], "evidence": "压力模型", **extra})

    add("other", "A", "X")
    for i in range(18):
        add(f"set{i}", "X", "X", set={f"bit{i}": True})
    add("done", "X", "Z")
    node = "A"
    for i in range(7):
        add(f"p{i}", node, str(i), "公共")
        node = str(i)
    add("hit", node, "Y", "目标", guard={"ok": True})
    if kind == "retry":
        add("error", "Y", "F", "公共", failure=True, guard={"retry": False})
        add("reset", "F", node, "公共", set={"retry": True})
        add("finish", "Y", "Z", "公共", guard={"retry": True})
    else:
        add("finish", "Y", "Z", "公共")
    return dict(version=2, start="A", initial=flags, requirements=["R1"], terminals=["Z"],
                states=list(dict.fromkeys([e["from"] for e in edges]+["Z"])), edges=edges,
                modules={"公共": [], "旁路": [], "目标": []})


def evaluate(skill):
    sys.path.insert(0, str(skill / "scripts"))
    from model import normalize
    from paths import generate_paths
    from insights import impact_scope
    # 排除机器负载差异。这里单测状态数及展开上限，真实时钟由 CLI 集成测试覆盖。
    def plan(model, **opts):
        return generate_paths(normalize(model), clock=lambda: 0, **opts)

    standard = {c["id"]: plan(c["model"]) for c in json.loads(CASES.read_text("utf8"))}
    stress = {}
    for case in ("straight", "retry", "blocked", "short"):
        model = pressure(case)
        focus = set(impact_scope(model, ["目标"])["affected_edges"])
        stress[case] = plan(model, focus=focus, max_paths=1, max_steps=7 if case == "short" else 12)
    return {"standard": standard, "focus": stress}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, default=ROOT / "structured-review")
    opt = parser.parse_args()
    print(json.dumps(evaluate(opt.skill), ensure_ascii=False, indent=2))
