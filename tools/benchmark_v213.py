"""原图同输入比较。目标与观察变量只取题面，违规取值只用于离线回放。"""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import eval_v212 as original
import model_v21
import model_v212 as models
from cases_v212 import replay
from model import parse_model
from packet_v212 import DATA as PRIOR, read
from path_brief import restore_brief
from path_pack import pack_paths, unpack_paths
from paths import generate_paths
from snapshot import digest
from study_v213 import DATA, goal
from fixed_v213 import same


def case_run(model, label, case, steps, targeted):
    target, observe = goal(case)
    opts = dict(target=target, observe=observe) if targeted else {}
    result = generate_paths(model,max_steps=steps,**opts)
    payload = pack_paths(model,result)
    same(unpack_paths(model,payload),result,"路径回放")
    shortest = label["shortest"]
    visible = original.visible(label, {"packed":payload})
    smallest = bool(shortest) and any(replay(label,"".join(r[:len(shortest)])) for r in payload["paths"])
    return dict(visible=visible, shortest=smallest, paths=len(result["paths"]), stopped=result["stopped"])


def compare(folder, n):
    labels, cases = read("labels/gold",folder), read("cases",folder)
    source = models.split_lines(models.answer("x"+n,folder),labels)
    items = {}
    for case in cases:
        k = case["id"]
        if case["kind"] != "流程":
            continue
        _,start,raw = source[k].split("|")
        model = models.convert(start,raw,case["source"])
        items[k] = {("target" if use else "default")+str(steps):
                    case_run(model, labels[k], case, steps, use) for use in (False,True) for steps in (12,24)}
    return items


def six(count):
    cli = model_v21.SKILL/"scripts/review.py"
    pairs = {}
    with tempfile.TemporaryDirectory(prefix="六组 短路径") as folder:
        for k, text in model_v21.extraction().items():
            m = parse_model(text)
            outs = []
            for mode in ("--packed","--brief"):
                action, source, _, *limits = model_v21.options(k)
                cmd = [sys.executable,"-B","-X","utf8",cli,action,source,mode,
                       "--known-model",digest(m)[:16],*limits]
                output = subprocess.run(cmd,cwd=folder,input=text,capture_output=True,check=True,
                                        timeout=10,encoding="utf8").stdout
                outs.append(output)
            a,b = map(json.loads,outs)
            same(restore_brief(m,b),unpack_paths(m,a),"压缩还原 "+k)
            pairs[k] = dict(packed=count(outs[0]),brief=count(outs[1]),short=b)
        same(list(Path(folder).iterdir()), [], "命令只读")
    if sum(v["brief"] for v in pairs.values()) > 441:
        raise ValueError("T61 同字典短包超出预算")
    return pairs


def collect(count):
    result = {"six":six(count)}
    for name, folder in (("holdout",PRIOR),("stress",PRIOR/"stress")):
        data = [compare(folder,n) for n in "123"]
        same(data[1:], [data[0]]*2, name+" 三次独立提取的路径覆盖")
        result[name] = data[0]
    return result


if __name__=="__main__":
    enc = original.encoder()
    result = collect(lambda s:len(enc(s)))
    same(result,read("paths",DATA),"原图对比")
    print("同版字典",sum(row["brief"] for row in result["six"].values()))
