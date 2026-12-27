"""仅替换旧题的审查指南和路径展示，固定原始提取、作答和成功数，测算冷启动上限问题。"""
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import packet_v212 as old
import packet_v213 as new
from fixed_v213 import DATA, FINAL
from replay_v21 import encoder


def estimate(folder, count):
    prior = old.read("result",folder)["arms"]["d"]["summary"]
    review, hints = 0, 0
    for n in "123":
        rows = new.split_lines(new.answer("x"+n,folder),old.read("labels/gold",folder))
        head, body = old.parts("b"+n,folder)
        guide = old.read("resources",FINAL)["references/modeling.md"].strip()
        head = head.replace(old.documents()["modeling"],guide)
        head += "\n候选的前态按链顺序列所查变量在末步执行前的值。"
        base = count("\n".join([head,*body.values()])+"\n")
        for case in old.order(folder,int(n)):
            if case["kind"] != "流程":
                continue
            target, observe = new.goal(case)
            m = new.model_for(case, rows)
            result = new.generate_paths(m,target=target,observe=observe,max_steps=24)
            body[case["id"]] += " 候选链 " + new.view(new.brief_paths(m,result))
        review += base
        hints += count("\n".join([head,*body.values()])+"\n")-base
    fixed = prior["totals"]
    warm = review + hints + fixed["answer"]
    cold = warm + fixed["extract_in"] + fixed["extract_out"]
    return dict(previous=fixed, fixed_success=prior["success"], review=review, tool=hints,
                cold=cold, warm=warm, per_success=cold/prior["success"], reused=warm/prior["success"])


def collect():
    encode = encoder()
    return {k:estimate(folder,lambda text:len(encode(text))) for k,folder in
            [("holdout",old.DATA),("stress",old.DATA/"stress")]}


if __name__ == "__main__":
    result = collect()
    if result != old.read("estimate",DATA):
        raise ValueError("成本对照已变化")
    print(json.dumps(result,ensure_ascii=False,indent=2))
