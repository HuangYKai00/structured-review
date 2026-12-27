"""V2.7 新发试卷。默认逐题复算，不生成或改写任何答案。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify_v24 import D, P, read, fixed, q, same, encoder, recheck23
from eval_v212 import judge
from source_model import parse_source, expand_source
from path_brief import restore_brief
from paths import generate_paths
import blind24

F = D/"fresh"


def source_views():
    sheets, commands = {}, {}
    with TemporaryDirectory() as tmp:
        for case in q.order("t1"):
            key, src = case["id"], case["source"]
            (Path(tmp)/"流程.txt").write_text(src,"utf8")
            target, watch = q.prior.goal(case)
            args = ["paths","流程.txt","--target",target,"--max-steps","24"]
            for name in watch:
                args += ["--observe",name]
            args.append("--sheet")
            call = [sys.executable,"-B","-X","utf8",P/"scripts/review.py",*args]
            raw = subprocess.run(call,cwd=tmp,capture_output=True,check=True,
                                 encoding="utf8",timeout=15).stdout
            view = json.loads(raw)
            model = parse_source(src)
            same(expand_source(view["source"]),src,"原文")
            same(restore_brief(model,view),generate_paths(model,target=target,
                 observe=watch,max_steps=24),"短包复算")
            sheets[key] = raw
            commands[key] = subprocess.list2cmdline(["python","-B","-X","utf8","review.py",*args])
    return sheets, commands


def transfer(key, sheets):
    is_long = key[0]=="t"
    head, rows = q.parts(key,{} if is_long else q.plans(key))
    for k in ("references/evidence-policy.md","references/modeling.md"):
        head = head.replace(q.source.read("resources",q.DATA)[k].strip(),read(F/"resources.json")[k].strip())
    if is_long:
        head += "\nsource 分号分句，边号接动作，终点后 x1y0 为守卫，> 后为同步写入。"
        for case in q.order(key):
            k = case["id"]
            rows[k] = rows[k].replace(case["source"],"",1)+"\n"+sheets[k].rstrip("\n")
    return "\n".join([head,*rows.values()])+"\n"


def papers(sheets):
    for arm in "fght":
        for n in "123":
            k = arm+n
            yield k, fixed.packet(k,F) if arm in "fg" else transfer(k,sheets)


def score():
    enc = encoder()
    same(read(F/"resources.json"),read(D/"current/resources.json"),"受试说明")
    sheets, commands = source_views()
    cmd = sum(len(enc(s)) for s in commands.values())
    scores = {a:fixed.evaluate(a,enc,F) for a in "fg"}
    same(scores,read(F/"fixed/scores.json"),"固定题")
    same(blind24.score(),read(D/"blind/results.json"),"交叉试验")
    tests = {}
    for k, packet in papers(sheets):
        same(packet,(F/(k+".md")).read_text("utf8"),"题面 "+k)
        if k[0] in "fg":
            continue
        labels = q.source.read("labels/gold",q.corpus(k[0]))
        raw = recheck23.old.answer(k,F)
        responses = recheck23.old.split_lines(raw,labels)
        same(sorted(responses),sorted(labels),"答题数")
        rows = {i:judge(labels[i],s) for i,s in responses.items()}
        tests[k] = dict(inputs=len(enc(packet)),outputs=len(enc(raw)),commands=cmd if k[0]=="t" else 0,
                        sha256=sha256((packet+raw).encode()).hexdigest(),rows=rows)
    result = {}
    for arm in "ht":
        runs = [tests[arm+n] for n in "123"]
        rows = [row for run in runs for row in run["rows"].values()]
        totals = {name:sum(r[name] for r in rows) for name in
                  "fields reason grade_ok defect hit proven success missed false_alarm".split()}
        cost = sum(r["inputs"]+r["outputs"]+r["commands"] for r in runs)
        result[arm] = dict(tasks=len(rows),tokens=cost,per_case=cost/len(rows),**totals,runs=runs)
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare",action="store_true")
    parser.add_argument("--freeze",action="store_true")
    args = parser.parse_args()
    if args.prepare:
        for k, text in papers(source_views()[0]):
            if k[0] in "ht":
                with (F/(k+".md")).open("x",encoding="utf8",newline="\n") as fp:
                    fp.write(text)
    else:
        result = score()
        target = F/"results.json"
        if args.freeze:
            with target.open("x",encoding="utf8",newline="\n") as fp:
                print(json.dumps(result,ensure_ascii=False,indent=2),file=fp)
        else:
            same(result,read(target),"新答卷")
        print({a:{k:v for k,v in r.items() if k!="runs"} for a,r in result.items()})
