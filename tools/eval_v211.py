"""V2.1.1 固定题包与逐轮计分。出题只使用冻结指南、题面和路径。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_v21 as prior

DATA = prior.DATA.parent / "v211eval"
SKILL = prior.old.old.SKILL


def load(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def resources():
    return {name: (SKILL / name).read_text("utf8")
            for name in prior.load("final/v2.1.0") | {"references/extract.md": ""}}


def packet(key):
    # 复用旧题序、格式和路径。提取指南只在建模时加载，不加入固定审查题。
    text = prior.packet(("t" if key[0] == "v" else "u") + key[1])
    docs = load("v2.1.1")
    visible = prior.old.previous.prior.visible
    for name, doc in prior.load("final/v2.1.0").items():
        if name == prior.old.MODEL_GUIDE and key[0] == "v":
            continue
        before, after = visible(doc), visible(docs[name])
        if before != after:
            if text.count(before) != 1:
                raise ValueError("无法定位 " + name)
            text = text.replace(before, after, 1)
    return text


def answer(key):
    return (DATA / "outputs" / (key + ".txt")).read_text("utf8")


def evaluate(arm, encode):
    if arm in "tu":
        return prior.evaluate(arm, encode)
    return prior.old.previous.prior.evaluate_packets(
        arm, encode, arm == "v", packet, answer, load("alignment"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--packet", choices=[a+n for a in "vw" for n in "123"])
    args = parser.parse_args()
    if args.freeze:
        docs = resources()
        if 'version: "2.1.1"' not in docs["SKILL.md"]:
            raise ValueError("版本不符")
        (DATA / "outputs").mkdir(exist_ok=True)
        with (DATA / "v2.1.1.json").open("x", encoding="utf8", newline="\n") as fp:
            print(json.dumps(docs, ensure_ascii=False, indent=2), file=fp)
    elif args.packet:
        print(packet(args.packet), end="")
    else:
        encode = prior.encoder()
        print(json.dumps({a: evaluate(a, encode) for a in "tuvw"}, ensure_ascii=False, indent=2))
