"""只读题面。压力组 b 仅指南、o 旧提取、t 受控文本，迁移组 r 仅指南、h 按需建模。"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixed_v22 as fixed
import packet_v212 as source
import packet_v213 as prior
from source_model import parse_source

DATA = fixed.DATA
STRESS = source.DATA / "stress"


def corpus(arm):
    return prior.DATA if arm in "rh" else STRESS


def order(key):
    if key[0] in "rh":
        return prior.order(key[1])
    return source.order(STRESS, int(key[1]))


def plans(key):
    if key[0] in "br":
        return {}
    cases = order(key)
    raw = {}
    if key[0] == "o":
        raw = prior.split_lines(prior.answer("x"+key[1], STRESS), {r["id"] for r in cases})
    shown = {}
    for case in cases:
        k, text = case["id"], case["source"]
        options = prior.request(case, "t") if key[0] == "h" else None
        if options is None:
            if key[0] == "h":
                continue
            target, observe = prior.goal(case)
            options = dict(target=target, observe=observe, max_steps=24)
        model = prior.model_for(case, raw) if raw or "守卫|" in text else parse_source(text)
        result = prior.generate_paths(model, **options)
        payload = prior.brief_paths(model, result)
        fixed.prior.same(prior.restore_brief(model,payload),result,"短包还原")
        shown[k] = prior.view(payload)
    return shown


def parts(key, candidates):
    folder = fixed.prior.FINAL if key[0] == "o" else DATA
    docs = source.read("resources", folder)
    note = "表中从0开始，9结束，初值、守卫和写入用布尔量，-为空。候选的前态按链顺序列所查变量在末步执行前的值。"
    head = "\n".join([docs["references/evidence-policy.md"].strip(),
                      docs["references/modeling.md"].strip(), source.HEADER, note])
    body = {}
    for case in order(key):
        k = case["id"]
        body[k] = source.prompt_row(case) + (" 候选链 " + candidates[k] if k in candidates else "")
    return head, body


def packet(key):
    head, body = parts(key, plans(key))
    return "\n".join([head, *body.values()]) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", choices=[a+n for a in "botrh" for n in "123"])
    print(packet(parser.parse_args().key), end="")
