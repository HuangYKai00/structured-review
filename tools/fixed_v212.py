"""同一固定集重新作答。核实运行文档和题面后复用已冻结的出题器，独立存答卷。"""
from pathlib import Path
import argparse
import sys
import json

sys.path.insert(0,str(Path(__file__).resolve().parent))
import eval_v211 as old
from packet_v212 import DATA

FIXED = DATA/"fixed"


def check_live():
    before = old.load("v2.1.1")
    before["SKILL.md"] = before["SKILL.md"].replace('version: "2.1.1"', 'version: "2.1.2"')
    if old.resources()!=before:
        raise ValueError("固定题所用技能材料已变化")


def packet(key):
    # V2.1.2 可见资料与 V2.1.1 相同。历史复算始终使用冻结版。
    return old.packet(("v" if key.startswith("y") else "w")+key[1])


def answer(key):
    return (FIXED/(key+".txt")).read_text("utf8")


def evaluate(arm,encode):
    if arm in "vw":
        return old.evaluate(arm,encode)
    mapping = json.loads((FIXED/"alignment.json").read_bytes())
    return old.prior.old.previous.prior.evaluate_packets(arm,encode,arm=="y",packet,answer,mapping)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet",choices=[a+n for a in "yz" for n in "123"])
    args=parser.parse_args()
    if args.packet:
        check_live()
        print(packet(args.packet),end="")
    else:
        enc=old.prior.encoder()
        print(json.dumps({a:evaluate(a,enc) for a in "vwyz"},ensure_ascii=False,indent=2))
