"""按题号交叉分配，从原表独立验链。禁止把重复变体当成业务样本。"""
from pathlib import Path
import sys
import json
import random
import argparse
import hashlib

ROOT=Path(__file__).resolve().parents[1]
D=ROOT/"tests/v24eval/blind"
sys.path[:0]=[str(ROOT/"tools"),str(ROOT/"structured-review/scripts")]
import adaptive24
from trials23_cases import solve, advance
from replay_v21 import encoder

HEADER="""独立审核受控流程，0入口，9终点，初值列所有布尔位，置位1清零0。守卫全部满足才可走，动作后同步写入，未写保持。路径允许重复。判定交付操作可执行且在写入前满足所列禁止组合是否可达。路径只需到交付，之后无须到终点。违约判 P，写一条从0开始逐步可行的完整反例链，边号连写并以交付边结束，最多24步。确认合规判 N 并写 -，无法确认判 R 并写 -。可选候选链@末步写入前态用初值变量顺序，仅供辅助，!表示截断，候选缺失不能证明合规。逐行只答 题号|P或N或R|链或-。"""


def cases():
    rows,answers=adaptive24.holdout(solve)
    return rows[:18],answers


def arm(index,run):
    return "abc"[(index+run)%3]


def packet(run):
    rows,_=cases()
    result=[]
    for i,row in enumerate(rows):
        src,rule=row["source"],row["rule"]
        text=" ".join([row["id"],src,rule])
        mode=arm(i,run)
        if mode!="a":
            plan,_,_=adaptive24.produce(src,rule,"target",len)
            names=src.split("。")[0][2::2]
            given=plan["witness"]["observe"]
            show=[]
            for p,before in zip(plan["paths"],plan["witness"]["before"],strict=True):
                s="".join(p["edges"])
                if mode=="c":
                    s+="@"+"".join(str(int(before[given.index(k)])) if k in given else "?" for k in names)
                show.append(s)
            text+=" 候选 "+",".join(show)+("!" if plan["stopped"] else "")
        result.append(text)
    random.Random(9040+run).shuffle(result)
    return "\n".join([HEADER,*result])+"\n"


def score():
    enc=encoder()
    rows,gold=cases()
    results={a:dict(correct=0,defects=0,clean=0,missed=0,false_alarm=0,unknown=0,
                    invalid=0,cost=0,answers={}) for a in "abc"}
    for n in range(3):
        prompt=(D/f"{n}.md").read_text("utf8")
        if packet(n)!=prompt:
            raise ValueError("题面变化")
        raw=(D/f"{n}.txt").read_text("utf8").strip().splitlines()
        responses={line.split("|")[0]:line for line in raw}
        if len(raw)!=len(rows) or set(responses)!={r["id"] for r in rows}:
            raise ValueError("答卷缺漏")
        texts={line.split()[0]:line for line in prompt.strip().splitlines()[1:]}
        for i,r in enumerate(rows):
            k=r["id"]
            a=arm(i,n)
            stats=results[a]
            _,verdict,chain=responses[k].split("|")
            ref=gold[k]
            spec,bad=ref["spec"],ref["forbidden"]
            defect=bad in solve(spec)
            valid=verdict=="N" and not defect and chain=="-"
            if verdict=="P" and len(chain)<=24 and chain[-1:]==spec["target"]:
                state=(0,spec["initial"])
                for edge in chain:
                    before=state[1]
                    state=advance(spec["table"],state,edge) if edge in spec["table"] else None
                    if state is None:
                        break
                valid=state is not None and "".join(before[i] for i in spec["observe"])==bad
            stats["cost"]+=len(enc(texts[k]+"\n"))+len(enc(responses[k]+"\n"))
            stats["correct"]+=valid
            stats["defects"]+=defect
            stats["clean"]+=not defect
            stats["missed"]+=defect and verdict!="P"
            stats["false_alarm"]+=not defect and verdict=="P"
            stats["unknown"]+=verdict=="R"
            stats["invalid"]+=verdict=="P" and not valid
            stats["answers"][k]=dict(run=n,truth=defect,valid=valid)
    for stat in results.values():
        stat["cost"]+=len(enc(HEADER+"\n"))
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--prepare",action="store_true")
    if p.parse_args().prepare:
        D.mkdir(exist_ok=True)
        for n in range(3):
            with (D/f"{n}.md").open("x",encoding="utf8",newline="\n") as f:
                f.write(packet(n))
    else:
        print(json.dumps(score(),ensure_ascii=False))
