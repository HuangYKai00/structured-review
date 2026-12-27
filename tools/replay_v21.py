"""按旧版题序、格式和分数口径复算。只读有版本号的资料及答卷。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v203 as old
from packet_v21 import DATA


def load(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def packet(key):
    base = {"r":"p", "s":"q", "t":"p", "u":"q"}[key[0]] + key[1]
    text = old.packet(base)
    docs = load(("final/" if key[0] in "tu" else "") + "v2.1.0")
    for name, previous in old.read("v2.0.3").items():
        if name == old.MODEL_GUIDE and base.startswith("p"):
            continue
        before = old.previous.prior.visible(previous)
        after = old.previous.prior.visible(docs[name])
        if after != before:
            if text.count(before) != 1:
                raise ValueError(name + " 无法定位")
            text = text.replace(before, after)
    return text


def answer(key):
    folder = DATA / "final" if key[0] in "tu" else DATA
    return (folder / "outputs" / (key+".txt")).read_text("utf8")


def evaluate(arm, encode):
    if arm in "pq":
        return old.evaluate(arm, encode)
    prefix = "final/" if arm in "tu" else ""
    return old.previous.prior.evaluate_packets(arm, encode, arm in "rt", packet, answer, load(prefix+"labels/alignment"))


def encoder():
    import os
    import tiktoken
    cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
    if cache.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
    return tiktoken.get_encoding("cl100k_base").encode_ordinary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", choices=[a+n for a in "rstu" for n in "123"])
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.packet:
        print(packet(args.packet), end="")
    else:
        encode = encoder()
        print(json.dumps({a:evaluate(a, encode) for a in ("pqrs" if args.pilot else "pqtu")}, ensure_ascii=False, indent=2))
