"""只读复算四轮开发证据。长文比较限定为已持文件和确需重传受控段两种情景。"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_v24 import D, P, OLD, read, same, encoder, release_v21
from answers24 import F, score
from long_cost23 import PADDING, launch
from path_brief import restore_brief
from source_model import parse_source


def long_cli():
    frozen = read(D.parent/"v23eval/trial/c.json")
    rows = read(D.parent/"v23eval/trial/cases.json")
    cases = [c for c in rows if c["kind"]=="长环" and c["id"] in frozen]
    same(len(cases),20,"长环数量")
    encode = encoder()
    count = lambda s:len(encode(s))

    def run(case):
        k, src = case["id"], case["source"]
        options = frozen[k]["options"]
        flags = dict(reliable=True,repeat="重试" in src,recovery="恢复" in src,
                     bounded="恢复" in src,multi_guard="且" in src,cross_module="/" in src)
        signals = json.dumps({k:v for k,v in flags.items() if v},separators=(",",":"))
        args = ["--source-text","--brief","--max-steps",str(options["max_steps"]),
                "--target",options["target"]]
        for name in options["observe"]:
            args.extend(["--observe",name])
        model = parse_source(src)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"signals.json").write_text(signals,"utf8")
            (root/"extracted.txt").write_text(src,"utf8")
            fence = chr(96)*3
            doc = PADDING+f"{fence}review:核验\n{src}\n{fence}\n"+PADDING
            (root/"long.md").write_text(doc,"utf8")
            standalone, direct = launch(root,P/"scripts/review.py",["paths","extracted.txt",*args],count)
            section, auto = launch(root,P/"scripts/review.py",
                ["paths","long.md","--section","核验","--auto","signals.json",*args],count)
        line = PADDING.count("\n")+2
        same(section["section"],["核验",line,line],"行号")
        plan = restore_brief(model,section["plan"])
        same(plan["summary"]["executed"],False,"仅验证计划")
        same(plan["witness"]["target"],options["target"],"目标")
        held = direct["command"]+direct["stdout"]
        total = auto["command"]+auto["stdout"]+count(signals)
        return k,dict(held=held,repeat=held+count(src),auto=total,signals=count(signals),
                      direct=direct,section=auto,identical=standalone==section["plan"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        measured = dict(pool.map(run,cases))
    mean = {k:sum(v[k] for v in measured.values())/len(cases) for k in ("held","repeat","auto")}
    return dict(mean=mean,identical=sum(v["identical"] for v in measured.values()),rows=measured)


def verify():
    last = read(D/"release.json")
    pkg = release_v21.package(P)[0]
    same(last["rehearsal"]["restored"],True,"演练回退")
    for k in ("workspace","agents"):
        same({f:last["sources"][k][f] for f in pkg},pkg,k)
    prior = read(D/"comparison-v230.json")
    same(prior["package"]["sha256"],read(D/"baseline.json")["sha256"],"V2.3.0")
    same(prior["adaptive"],read(D/"v2.3.1/metrics.json")["adaptive"],"首阶段未改路径")
    same(score(),read(F/"results.json"),"本版答卷")
    same(long_cli(),read(D/"long.json"),"长文实际命令")
    fresh = read(F/"fixed/scores.json")
    reference = read(OLD/"fixed/scores.json")
    for arm in "fg":
        for row, old in zip(fresh[arm]["runs"],reference[arm]["runs"],strict=True):
            for field in ("counts","grade_errors","clean_flagged","deviations"):
                same(row[field],old[field],row["id"]+field)
    result = {}
    for version in ("2.3.1","2.3.2","2.3.3","2.4.0","2.5.0","2.6.0","2.7.0"):
        root = D/("v"+version)
        m, c, compat = [read(root/(k+".json")) for k in ("metrics","checks","compat")]
        same(m["package"]["version"],version,"版本")
        same(sum(m["files"].values()),m["context"],"整包")
        same(sum(m["groups"].values()),c["deferred"],"工具估值")
        same(m["paths"],read(D/"v2.3.1/metrics.json")["paths"],"旧路径")
        same([compat[k] for k in ("groups","history","extra","appended")],[16,128,6,16],"旧账")
        same(m["archived"]["prior_answers"],dict(h=60,t=36,s=36),"存档复算")
        same(m["archived"]["grade_errors"],[[]]*6,"证据")
        same(m["complexity"]["over_10"],0,"复杂度")
        if version=="2.7.0":
            same(m["package"],pkg,"发布包")
        if (root/"judge.json").exists():
            judge = read(root/"judge.json")
            same(list(map(sum,judge["scores"])),judge["totals"],"独立三评")
            same(median(judge["totals"]),judge["median"],"中位数")
        result[version] = c["total_tests"], c["plugin_eval"],m["context"]
    print(result)


if __name__=="__main__":
    verify()
