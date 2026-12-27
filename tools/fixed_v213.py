"""V2.1.3 固定题与前版同源，替换本版实际加载的说明。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v211 as old
import packet_v212 as base

DATA = base.DATA.parent / "v213eval"
FINAL = DATA / "final"
FIXED = FINAL / "fixed"
scorer = old.prior.old.previous.prior


def same(actual, expected, label):
    """不导入依赖开发环境分词器的旧版验收入口。"""
    if actual != expected:
        raise ValueError(label + " 与冻结资料不符")


def packet(key, folder=FINAL):
    text = old.packet(("v" if key.startswith("f") else "w") + key[1])
    current = base.read("resources", folder)
    for name, doc in old.load("v2.1.1").items():
        prev, new = scorer.visible(doc), scorer.visible(current[name])
        if prev == new or name == "references/extract.md":
            continue
        if name == "references/modeling.md" and key[0] == "f":
            continue
        if text.count(prev) != 1:
            raise ValueError("找不到唯一资源 " + name)
        text = text.replace(prev, new, 1)
    return text


def answer(key, folder=FINAL):
    return (folder / "fixed" / (key + ".txt")).read_text("utf8")


def evaluate(arm, encode, folder=FINAL):
    return scorer.evaluate_packets(arm, encode, arm == "f", lambda k:packet(k,folder),
                                   lambda k:answer(k,folder), base.read("alignment",folder/"fixed"))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", choices=[a+n for a in "fg" for n in "123"])
    print(packet(parser.parse_args().key), end="")
