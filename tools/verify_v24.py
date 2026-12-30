"""四阶段复算。默认验证当前包，不写基线。--capture 仅供开发冻结新版本使用。"""
import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile

T=Path(__file__).resolve().parent
ROOT=T.parent
P=ROOT/"structured-review"
D=ROOT/"tests/v24eval"
sys.path[:0]=[str(T),str(P/"scripts")]
import complexity, release_v21, eval_v211, trace_v21
import audit_source22, packet_v212, packet_v22 as q, recheck23
import fixed_v213 as fixed, trials23_score, budget23
from fixed_v23 import DATA as OLD
from fixed_v213 import same
from replay_v21 import encoder
from path_brief import restore_brief
from source_model import parse_source
from paths import generate_paths

def read(path):
    return json.loads(path.read_bytes())


def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n","utf8",newline="\n")


def snapshots(capture):
    stats=complexity.measure()
    if stats["summary"]["over_10"]:
        raise ValueError(stats["functions"][:4])
    ops=trace_v21.run()
    base=read(OLD.parent/"operations.json")
    same(ops,dict(base,scripts=ops["scripts"]),"21 条操作")
    for k,v in dict(complexity=stats,operations=ops,resources=eval_v211.resources()).items():
        file=D/"current"/(k+".json")
        if capture:
            save(file,v)
        same(v,read(file),k)
    return stats["summary"]


def archived(enc,count):
    # 不把存档答案表述为新一轮受试者。对齐、证据及误报逐题核验。
    source=read(OLD/"fixed/scores.json")
    for a in "fg":
        same(fixed.evaluate(a,enc,OLD),source[a],"固定答卷 "+a)
    new_costs=[sum(count(fixed.packet(a+n,D/"current")) for a in "fg") for n in "123"]
    trials=trials23_score.evaluation("abcd",count)
    same(trials,read(D.parent/"v23eval/trial/result.json"),"四组答卷")
    repeated=recheck23.scores(count)
    same(repeated,read(OLD/"recheck.json"),"迁移和压力原题")
    return dict(fixed=[{a:source[a]["runs"][i]["counts"] for a in "fg"} for i in range(3)],
                grade_errors=[r['grade_errors'] for group in source.values() for r in group["runs"]],
                clean_false=[r["clean_flagged"] for r in source["f"]["runs"]],
                updated_input=new_costs, prior_answers={k:v["success"] for k,v in repeated.items()},
                trials={a:r["summary"]["success"] for a,r in trials["arms"].items()})


def stress(count, sheet=False):
    # 同一受控原文和独立旧答卷，候选展示由实际命令和原样标准输出替换。
    from subprocess import list2cmdline
    extra={"return":0, "command":0, "body":0, "answer":0}
    cases=q.order("t1")
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            src=case["source"]
            (Path(tmp)/"流程.txt").write_text(src,"utf8")
            target,watch=q.prior.goal(case)
            args=["paths","流程.txt","--target",target,"--max-steps","24"]
            for name in watch:
                args.extend(["--observe",name])
            args+=["--sheet"] if sheet else ["--source-text","--brief"]
            out=subprocess.run([sys.executable,"-B","-X","utf8",P/"scripts/review.py",*args],
                    cwd=tmp,capture_output=True,encoding="utf8",check=True,timeout=15).stdout
            short=json.loads(out)
            if sheet:
                from source_model import expand_source
                same(expand_source(short["source"]),src,"原文逐字还原")
            model=parse_source(src)
            same(restore_brief(model,short),generate_paths(model,target=target,observe=watch,max_steps=24),"全量回放")
            extra["return"]+=3*count(out)
            extra["command"]+=3*count(list2cmdline(["python","-B","-X","utf8","review.py",*args]))
    docs=eval_v211.resources()
    for n in "123":
        key="t"+n
        head,body=q.parts(key,{})
        for k in ("references/evidence-policy.md","references/modeling.md"):
            head=head.replace(q.source.read("resources",q.DATA)[k].strip(),docs[k].strip())
        if sheet:
            head+="\nsource 分号分句，边号接动作，终点后 x1y0 为守卫，> 后为同步写入。"
            for c in cases:
                k=c["id"]
                body[k]=body[k].replace(c["source"],"",1)
        extra["body"]+=count("\n".join([head,*body.values()])+"\n")
        extra["answer"]+=count(recheck23.old.answer(key,OLD))
    return dict(extra,each=sum(extra.values())/36,without_command=(sum(extra.values())-extra["command"])/36)


def graph():
    files={p.stem:p for p in (P/"scripts").glob("*.py")}
    deps={}
    for name,p in files.items():
        refs=set()
        for node in ast.walk(ast.parse(p.read_text("utf8"))):
            if isinstance(node,ast.ImportFrom):
                refs.add(node.module)
            elif isinstance(node,ast.Import):
                refs.update(n.name for n in node.names)
        deps[name]=refs & files.keys()
    reached=set()
    def visit(name,stack):
        if name in stack:
            raise ValueError("循环依赖 "+name)
        if name not in reached:
            for dep in deps[name]:
                visit(dep,stack|{name})
            reached.add(name)
    visit("review",set())
    same(sorted(reached),sorted(files),"入口依赖")
    return len(files)


def measure():
    # 只有成本测量用到分词器，离线结构和操作快照不依赖它。
    import context_cost
    import tiktoken
    enc=encoder()
    count=lambda s:len(enc(s))
    pkg=release_v21.package(P)[0]
    context_cost.ENC=tiktoken.get_encoding("cl100k_base")
    metrics=context_cost.collect()
    files=metrics["files"]
    bins={}
    for name in files:
        if name=="SKILL.md":
            continue
        path=Path(name)
        group=budget23.group(path)
        bins[group]=bins.get(group,0)+(len((P/path).read_text("utf8").encode("utf-16-le"))+7)//8
    routes={k:v["tokens"] for k,v in metrics["routes"].items()}
    root=packet_v212.DATA
    paths=dict(holdout=audit_source22._group(root,"holdout"),stress=audit_source22._group(root/"stress","stress"))
    same(paths,read(q.DATA/"paths.json"),"历史路径")
    proc=subprocess.run([sys.executable,"-B","-I","-X","utf8",T/"adaptive24.py"],
                        check=True,capture_output=True,encoding="utf8",timeout=60)
    model=json.loads(proc.stdout)
    out=dict(package=pkg,bytes=sum((P/f).stat().st_size for f in files),graph=graph(),files=files,
             context=sum(files.values()),routes=routes,groups=bins,deferred=sum(bins.values()),
             complexity=complexity.measure()["summary"],paths=paths,archived=archived(enc,count),
             adaptive=model,brief=stress(count))
    if '"--sheet"' in (P/"scripts/review_args.py").read_text("utf8"):
        out["sheet"]=stress(count,True)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--capture",action="store_true")
    mode.add_argument("--freeze",action="store_true")
    mode.add_argument("--prepare",action="store_true")
    args=parser.parse_args()
    if args.capture or args.prepare:
        print(snapshots(args.capture))
    else:
        import compat24
        if not args.freeze:
            snapshots(False)
        result=measure()
        folder=D/("v"+result["package"]["version"])
        if args.freeze:
            folder.mkdir(exist_ok=True)
            with (folder/"metrics.json").open("x",encoding="utf8",newline="\n") as f:
                print(json.dumps(result,ensure_ascii=False,indent=1),file=f)
        else:
            same(result,read(folder/"metrics.json"),"全量复算")
            same(compat24.check(),read(folder/"compat.json"),"台账副本")
        print({k:v for k,v in result.items() if k in ("package","brief","sheet","context","deferred","complexity")})
