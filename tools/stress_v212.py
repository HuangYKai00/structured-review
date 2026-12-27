"""独立探索集。只根据穷举难度抽样，禁止读取技能路径或任何评测答卷。"""
from pathlib import Path
import random
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from cases_v212 import DATA, save, solve, edges, flow

NAMES = "转入 冲销 校准 恢复 回退 拆分 暂存 续办 认领 变更 接管 扣留 退回 追加 转交 开启 提交 标记"
FLAGS = "abcdef"


def create(rng, key, length):
    def values(keys):
        return "".join(k+str(rng.randrange(2)) for k in sorted(keys))

    for _ in range(20000):
        start = values(FLAGS)
        rows = []
        for i in range(18):
            src = i % 5
            dest = rng.choice([v for v in range(5) if v!=src])
            pre = values(rng.sample(FLAGS,rng.choice((0,1,1,2))))
            post = values(rng.sample(FLAGS,rng.choice((1,2,2,3))))
            rows.append(f"{src}{dest}:{pre}>{post}")
        # 随机安全前置，与待核查 a、b 两个业务标记无交集。
        finish = f"{rng.randrange(1,5)}9:{values(rng.sample('cdef',1))}>"
        rows.append(finish)
        rng.shuffle(rows)
        target = chr(65+rows.index(finish))
        raw = " ".join(chr(65+i)+r for i,r in enumerate(rows))
        try:
            seen,path = solve(start,edges(raw),target,"a1b0")
        except ValueError:
            continue
        if len(seen)<2 or not (length[0]<=len(path)<=length[1]):
            continue
        acts = iter(NAMES.split())
        names = " ".join("终审" if r==finish else next(acts) for r in rows)
        return [key, f"{target}终审时，加急单a=1不得缺复核b=0",target+":a1b0",
                start,raw,"D" if path else "N",names]
    raise ValueError("未找到目标难度，保留失败记录")


def build():
    rng = random.Random(2122719)
    goals = [(0,0)]*4 + [(9,12)]*6 + [(13,16)]*2
    rng.shuffle(goals)
    pairs = [flow(create(rng,str(i),g)) for i,g in enumerate(goals,71)]
    return [q for q,_ in pairs],{q["id"]:g for q,g in pairs}


if __name__ == "__main__":
    cases, gold = build()
    folder = DATA/"stress"
    save(folder/"cases.json", cases)
    save(folder/"labels/gold.json",gold)
    (folder/"outputs").mkdir(exist_ok=True)
    print(len(cases), "题，最短违约链长度",sorted(len(v["shortest"]) for v in gold.values()))
