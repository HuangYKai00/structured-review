"""复算 V2.0.2 N/O 与 V2.0.3 P/Q。生成题包不提供答案或调用模型。"""
import argparse
import json
import os
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v202 as previous
from model import normalize
from model_pack import pack_model
from paths import generate_paths
from path_pack import pack_paths

old = previous.prior.old
DATA = previous.DATA.parent / "v203eval"
MODEL_GUIDE = "references/modeling.md"
TASK = ("每题均为独立首审。实际实现由题中完整状态机精确描述，仅有列明动作。"
        "failure 也发生转换。必要项失败阻塞验收。只按已知事实核对 R1，引用边号说明可行反例或排除理由。")


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def bundled(raw):
    # 与 paths --packed 相同的自含输出。每题携带独立的原始字典、假设与例外。
    model = normalize(raw)
    return dict(pack_paths(model, generate_paths(model)), dictionary=pack_model(model))


def packet(key):
    regular = key[0] == "p"
    docs = read("v2.0.3")
    names = old.prior.read_paths()
    fmt = (old.prior.DATA / "format.txt").read_text("utf8").strip()
    if not regular:
        names.append(MODEL_GUIDE)
        fmt += "\n" + TASK
    guide = "\n\n".join(previous.prior.visible(docs[name]) for name in names)
    cases = (old.prior.read if regular else old.read)("cases")
    random.Random(11700 + int(key[1])).shuffle(cases)
    rows = []
    for case in cases:
        row = case["id"] + " " + case["prompt"]
        if not regular:
            row += "\n" + old.brief(bundled(case["model"]))
        rows.append(row)
    return guide + "\n\n" + fmt + "\n\n" + "\n".join(rows) + "\n"


def answer(key):
    return (DATA / "outputs" / (key + ".txt")).read_text("utf8")


def evaluate(arm, encode):
    if arm in "no":
        return previous.evaluate(arm, encode)
    return previous.prior.evaluate_packets(arm, encode, arm == "p", packet, answer, read("alignment"))


def freeze():
    docs = previous.resources()
    assert 'version: "2.0.3"' in docs["SKILL.md"]
    (DATA / "outputs").mkdir(exist_ok=True)
    with (DATA / "v2.0.3.json").open("x", encoding="utf8", newline="\n") as fp:
        print(json.dumps(docs, ensure_ascii=False, indent=2), file=fp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--packet", choices=[arm+n for arm in "pq" for n in "123"])
    args = parser.parse_args()
    if args.freeze:
        freeze()
    elif args.packet:
        print(packet(args.packet), end="")
    else:
        import tiktoken
        cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
        if cache.is_dir():
            os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
        enc = tiktoken.get_encoding("cl100k_base").encode_ordinary
        print(json.dumps({a:evaluate(a, enc) for a in "nopq"}, ensure_ascii=False, indent=2))
