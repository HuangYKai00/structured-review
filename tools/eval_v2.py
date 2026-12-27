"""重放 V1.1/V2.0 对照。只生成题包、读取答卷，不调用模型。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_eval as prior
from score_eval import parse, score

SKILL = prior.ROOT / "structured-review"
DATA = prior.ROOT / "tests/v2eval"
sys.path.insert(0, str(SKILL / "scripts"))
from model import normalize
from paths import generate_paths, compact_paths


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def freeze():
    names = prior.read_paths() + ["references/modeling.md"]
    docs = {name: (SKILL / name).read_text("utf8") for name in names}
    assert 'version: "2.0.0"' in docs["SKILL.md"]
    with (DATA / "v2.0.json").open("x", encoding="utf8", newline="\n") as dest:
        dest.write(json.dumps(docs, ensure_ascii=False, indent=2) + "\n")


def brief(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def packet(arm, run):
    if arm == "d":
        return prior.packet(arm, run)
    docs = prior.read("v1.1") if arm == "f" else read("v2.0-pilot" if arm in "eg" else "v2.0")
    names = prior.read_paths()
    if arm in "gi":
        names.append("references/modeling.md")
    block = "\n\n".join(docs[p].strip() for p in names)
    instructions = "\n".join(x for x in block.splitlines() if not x.startswith(("metadata:", "  version:")))
    fmt = (prior.DATA / "format.txt").read_text("utf8").strip()
    cases = prior.read("cases") if arm in "eh" else read("cases")
    random.Random(11700 + run).shuffle(cases)
    if arm not in "eh":
        fmt += "\n每题均为独立首审。实际实现由题中完整状态机精确描述，仅有列明动作。guard 全部满足才可执行，随后 set 同步写入，其他变量不变，failure 也发生转换。必要项失败阻塞验收。只按已知事实核对 R1，引用边号说明可行反例或排除理由。"
    rows = []
    for case in cases:
        line = case["id"] + " " + case["prompt"]
        if arm not in "eh":
            line += "\n" + brief(case["model"])
        if arm in "gi":
            plan = compact_paths(generate_paths(normalize(case["model"])))
            assert not plan["stopped"] and not any(p.get("assumptions") for p in plan["paths"])
            line += "\n生成的候选前缀或路径（未执行）" + brief([p["edges"] for p in plan["paths"]])
            line += " 未覆盖边及原因 " + brief(plan["uncovered"])
        rows.append(line)
    return instructions + "\n\n" + fmt + "\n\n" + "\n".join(rows) + "\n"


def answer(key):
    folder = prior.DATA if key.startswith("d") else DATA
    return (folder / "outputs" / (key + ".txt")).read_text("utf8")


def fingerprint(key):
    source = packet(key[0], int(key[1]))
    return hashlib.sha256((source + answer(key)).encode()).hexdigest()


def evaluate(arm, encode):
    loader = prior.read if arm in "deh" else read
    gold = loader("gold")
    categories = {c["id"]: c["category"] for c in loader("cases")}
    audits = (prior.read if arm == "d" else read)("pilot-alignment" if arm in "efg" else "alignment")
    results = []
    for n in (1, 2, 3):
        key = arm + str(n)
        entry = audits[key]
        if entry["sha256"] != fingerprint(key):
            raise ValueError(key + " 题包或答卷已变化，需复核")
        rows = parse(answer(key))
        mapping = {k: entry["map"].get(k, []) for k in rows}
        out = score(gold, rows, mapping, categories)
        if arm in "fgi":
            # 金标逐题附已核验的反例或排除条件，仅检查六个可达违约的具体动作链。
            lines = {s.split("|")[0]:s.replace(" ", "") for s in answer(key).splitlines()}
            # 03、10 依靠守卫不可满足证明，10 的 e1→e3 只是进入超时的前缀。
            chains = {k:re.match(r"e\d+(?:→e\d+)+", v["note"]) for k,v in gold.items()
                      if v["roots"] and k not in {"03", "10"}}
            out["counterexamples"] = {k:m[0] in lines[k] for k,m in chains.items()}
        clean = [k for k in gold if not gold[k]["roots"] and gold[k].get("trigger", True)]
        seconds = prior.read("times")[key] if arm == "d" else entry["seconds"]
        out.update(id=key, seconds=seconds, clean=len(clean),
                   clean_flagged=sum(bool(rows[k]["roots"]) for k in clean),
                   input_tokens=len(encode(packet(arm, n))), output_tokens=len(encode(answer(key))))
        results.append(out)
    common = set.intersection(*(set(r["levels"]) for r in results))
    varied = sorted(k for k in common if len({r["levels"][k] for r in results}) > 1)
    return dict(runs=results, common=len(common), varied=varied)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=Path)
    parser.add_argument("--freeze", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        freeze()
    if args.packets:
        args.packets.mkdir(exist_ok=False)
        for arm in "efghi":
            for run in (1, 2, 3):
                text = packet(arm, run)
                (args.packets / f"{arm}{run}.txt").write_bytes(text.encode())
                print(arm, run, len(text))
    elif not args.freeze:
        import tiktoken
        cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
        if cache.is_dir():
            os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
        encode = tiktoken.get_encoding("cl100k_base").encode_ordinary
        print(json.dumps({k: evaluate(k, encode) for k in "dhfieg"}, ensure_ascii=False, indent=2))
