"""同题对照 H/L、I/M，保留 J/K 预试。只离线复算，不执行产品或调用模型。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_v2 as old
from score_eval import parse, score, rate

DATA = old.prior.ROOT / "tests/v201eval"
BASE = {"h":"h", "i":"i", "j":"h", "k":"i", "l":"h", "m":"i"}


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf8"))


def freeze():
    docs = {key: (old.SKILL / key).read_text("utf8") for key in old.read("v2.0")}
    assert 'version: "2.0.1"' in docs["SKILL.md"]
    with (DATA / "v2.0.1.json").open("x", encoding="utf8", newline="\n") as fp:
        fp.write(json.dumps(docs, ensure_ascii=False, indent=2) + "\n")


def visible(doc):
    return "\n".join(x for x in doc.strip().splitlines() if not x.startswith(("metadata:", "  version:")))


def packet(key):
    arm = key[0]
    text = old.packet(BASE[arm], int(key[1]))
    if arm in "jklm":
        docs = read("v2.0.1-pilot" if arm in "jk" else "v2.0.1")
        for name, doc in old.read("v2.0").items():
            if doc == docs[name]:
                continue
            if text.count(visible(doc)) != 1:
                raise ValueError("无法配对版本资料 " + name)
            text = text.replace(visible(doc), visible(docs[name]), 1)
    return text


def answer(key):
    if key[0] in "hi":
        return old.answer(key)
    return (DATA / "outputs" / (key + ".txt")).read_text("utf8")


def fingerprint(key):
    return hashlib.sha256((packet(key) + answer(key)).encode()).hexdigest()


def evidence(rows, mapping, labels):
    grades, deviations, sources = {}, [], {}
    for case, row in rows.items():
        used = set()
        for root, pos in zip(row["roots"], mapping[case]):
            if pos is None or pos in used:
                continue
            used.add(pos)
            key = f"{case}.{pos+1}"
            actual, expected = root["grade"], labels[case][pos]
            grades[key] = actual
            if actual == "E3":
                # 本题集均为给定材料，不把未标出处当成实际执行。
                sources[key] = next((label for label in ("所给记录", "本轮实测")
                                     if root["reason"].lstrip("「【 ").startswith(label)), None)
            if actual != expected:
                deviations.append([key, expected, actual])
    return dict(grades=grades, grade_errors=deviations, e3_source_prefix=sources,
                grade_accuracy=rate(len(grades)-len(deviations), len(grades)))


def evaluate(arm, encode):
    audits = (old.read if arm in "hi" else read)("pilot-alignment" if arm in "jk" else "alignment")
    return evaluate_packets(arm, encode, BASE[arm] == "h", packet, answer, audits)


def evaluate_packets(arm, encode, regular, packet, answer, audits):
    """沿用同一组独立根因、标注、复核映射与分母，分别校验每轮输入和答复。"""
    load = old.prior.read if regular else old.read
    gold = load("gold")
    labels = read("grades")["regular" if regular else "models"]
    if {k:len(v) for k,v in labels.items()} != {k:len(v["roots"]) for k,v in gold.items()}:
        raise ValueError("证据标注与根因不匹配")
    cats = {c["id"]:c["category"] for c in load("cases")}
    results = []
    for n in "123":
        key = arm + n
        audit = audits[key]
        prompt, raw = packet(key), answer(key)
        if audit["sha256"] != hashlib.sha256((prompt + raw).encode()).hexdigest():
            raise ValueError("输入或答复变化，需重新核对 " + key)
        rows = parse(raw)
        mapping = {k:audit["map"].get(k, []) for k in rows}
        out = score(gold, rows, mapping, cats)
        out.update(evidence(rows, mapping, labels))
        out.update(id=key, input_tokens=len(encode(prompt)), output_tokens=len(encode(raw)))
        clean = [k for k in gold if not gold[k]["roots"] and gold[k].get("trigger", True)]
        out.update(clean=len(clean), clean_flagged=sum(bool(rows[k]["roots"]) for k in clean))
        if not regular:
            lines = {s.split("|")[0]:s.replace(" ", "") for s in raw.splitlines()}
            out["chains"] = {q:gold[q]["note"].split("，")[0].split("。")[0] in lines[q]
                             for q in ("01", "04", "05", "07", "09", "12")}
        results.append(out)
    common = set.intersection(*(set(r["grades"]) for r in results))
    change = {q:[r["grades"][q] for r in results] for q in sorted(common)
              if len({r["grades"][q] for r in results}) > 1}
    return dict(runs=results, common=len(common), grade_drift=change,
                grade_stability=rate(len(common)-len(change), len(common)),
                level_drift=sorted(q for q in common if len({r["levels"][q] for r in results}) > 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--freeze", action="store_true")
    opts.add_argument("--packet", choices=[arm+n for arm in BASE for n in "123"])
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
        encode = tiktoken.get_encoding("cl100k_base").encode_ordinary
        print(json.dumps({k:evaluate(k, encode) for k in BASE}, ensure_ascii=False, indent=2))
