"""从冻结资料生成无答案的独立对照输入，文件仅供评测会话读取。"""
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests/evaluation"
ARMS = {"a": None, "b": "v1.0", "c": "v1.0.3", "d": "v1.1"}


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def packet(arm, run):
    cases = read("pilot" if run == 0 else "stress" if run > 3 else "cases")
    random.Random(11700 + run).shuffle(cases)
    instructions = ""
    if ARMS[arm]:
        docs = read(ARMS[arm])
        paths = read_paths()
        block = "\n\n".join(docs[p].strip() for p in paths)
        instructions = "\n".join(line for line in block.splitlines()
                                  if not line.startswith(("metadata:", "  version:"))) + "\n\n"
    text = (DATA / "format.txt").read_text("utf8").strip()
    return instructions + text + "\n\n" + "\n".join(c["id"] + " " + c["prompt"] for c in cases) + "\n"


def read_paths():
    baseline = json.loads((ROOT / "tools/context-v1.0.3.json").read_text("utf8"))
    return baseline["routes"]["方法对照题组（跨对象，各资源只读一次）"]["files"]


if __name__ == "__main__":
    target = Path(sys.argv[1])
    target.mkdir(exist_ok=False)
    for arm in ARMS:
        for run in range(7 if arm in ("c", "d") else 4):
            (target / f"{arm}{run}.txt").write_text(packet(arm, run), encoding="utf8", newline="\n")
    print(target)
