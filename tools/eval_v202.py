"""同题对照 V2.0.1 的 L/M 和 V2.0.2 的 N/O。仅离线复算。"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v201 as prior

DATA = prior.DATA.parent / "v202eval"
BASE = {"n": "l", "o": "m"}


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def resources():
    return {name: (prior.old.SKILL / name).read_text("utf8") for name in prior.read("v2.0.1")}


def packet(key):
    text = prior.packet(BASE[key[0]] + key[1])
    docs = read("v2.0.2")
    for name, previous in prior.read("v2.0.1").items():
        if name == "references/modeling.md" and key[0] == "n":
            continue
        old, current = map(prior.visible, (previous, docs[name]))
        if old != current:
            if text.count(old) != 1:
                raise ValueError("无法配对资料 " + name)
            text = text.replace(old, current, 1)
    return text


def answer(key):
    return (DATA / "outputs" / (key + ".txt")).read_text("utf8")


def evaluate(arm, encode):
    if arm in "lm":
        return prior.evaluate(arm, encode)
    return prior.evaluate_packets(arm, encode, arm == "n", packet, answer, read("alignment"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--packet", choices=[a+n for a in BASE for n in "123"])
    args = parser.parse_args()
    if args.freeze:
        docs = resources()
        assert 'version: "2.0.2"' in docs["SKILL.md"]
        with (DATA / "v2.0.2.json").open("x", encoding="utf8", newline="\n") as fp:
            print(json.dumps(docs, ensure_ascii=False, indent=2), file=fp)
    elif args.packet:
        print(packet(args.packet), end="")
    else:
        import tiktoken
        cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
        if cache.is_dir():
            os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
        enc = tiktoken.get_encoding("cl100k_base").encode_ordinary
        print(json.dumps({a: evaluate(a, enc) for a in "lmno"}, ensure_ascii=False, indent=2))
