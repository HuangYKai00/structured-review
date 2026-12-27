"""T76 真实 CLI 复算。仅把重复提交受控段计入重传情景，段外文字不计收益。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tests/v23eval"
OLD = Path.home() / "AppData/Local/CodexSkillTools/verified-v220-1798380262566/workspace/scripts/review.py"
NEW = ROOT / "structured-review/scripts/review.py"
PADDING = "历史索引与旧流程已归档，不参与本轮核验。\n" * 120
sys.path.insert(0, str(ROOT/"tools"))
from replay_v21 import encoder
from trials23 import read, digest


def launch(tmp, entry, arguments, count):
    args = ["-B", "-X", "utf8"]
    proc = subprocess.run([sys.executable, *args, str(entry), *arguments], cwd=tmp,
                          capture_output=True, encoding="utf8", timeout=20)
    if proc.returncode:
        raise ValueError(f"CLI 退出 {proc.returncode}，{proc.stderr}")
    # 统一省略两端机器相关的绝对目录，保留全部实际参数和脚本名。
    command = subprocess.list2cmdline(["python", *args, entry.name, *arguments])
    return json.loads(proc.stdout), dict(command=count(command), stdout=count(proc.stdout),
                                         sha256=digest(proc.stdout))


def projection(plan):
    states = plan["witness"]["before"]
    value = ",".join(plan["paths"]) + "@" + ",".join(
        "".join(str(int(bit)) for bit in row) for row in states)
    if plan.get("stopped"):
        value += "!" + ",".join(plan["stopped"])
    return value


def measure(case, frozen, count):
    src, key, kind = case["source"], case["id"], case["kind"]
    flags = dict(reliable=True, repeat="重试" in src, recovery="恢复" in src, bounded="恢复" in src,
                 multi_guard="且" in src, cross_module="/" in src)
    signals = json.dumps({k:v for k,v in flags.items() if v}, separators=(",", ":"))
    rule = case["rule"]
    target, observe = rule[1], list(rule[3:rule.index("，"):2])
    limit = frozen["options"]["max_steps"]
    args = ["--source-text", "--brief", "--max-steps", str(limit), "--target", target]
    for name in observe:
        args += ["--observe", name]
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root/"signals.json").write_text(signals, "utf8")
        (root/"extracted.txt").write_text(src, "utf8")
        doc = PADDING + "```review:核验\n" + src + "\n```\n" + PADDING
        (root/"long.md").write_text(doc, "utf8")
        data, new = launch(root, NEW, ["paths","long.md","--section","核验","--auto","signals.json",*args], count)
        line = PADDING.count("\n")+2
        if data["section"] != ["核验", line, line]:
            raise ValueError(key+" 段落定位偏移")
        plan = data["plan"]
        witness = plan["witness"]
        if (witness["target"], witness["observe"]) != (target, observe) or plan["executed"]:
            raise ValueError(key+" 观察范围或执行标记不符")
        actual = plan.get("limits",{}).get("max_steps",12)
        row = dict(kind=kind, requested=limit, actual=actual, paths=len(plan["paths"]),
                   matches=projection(plan)==frozen["view"], stopped=plan.get("stopped",[]))
        if kind == "长环":
            baseline, old = launch(root, OLD, ["paths","extracted.txt",*args], count)
            if baseline != plan:
                raise ValueError(key+" 两版计划不相同")
            held = old["command"] + old["stdout"]
            auto = new["command"] + new["stdout"] + count(signals)
            row.update(old=old, new=new, plan_equal=True, costs=dict(
                old_command=old["command"], new_command=new["command"], old_stdout=old["stdout"],
                new_stdout=new["stdout"], signals=count(signals), segment=count(src),
                old_held=held, old_repeated=held+count(src), new_total=auto,
                saved_held=held-auto, saved_repeated=held+count(src)-auto))
    return key, row


def compare():
    encode = encoder()
    frozen = read("c")
    for name, expected in read("freeze_c")["files"].items():
        if name in ("cases", "c") and digest((DATA/"trial"/(name+".json")).read_text("utf8")) != expected:
            raise ValueError("冻结输入已修改 "+name)
    cases = [r for r in read("cases") if r["id"] in frozen]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = dict(pool.map(lambda c:measure(c, frozen[c["id"]], lambda s:len(encode(s))), cases))
    long = [r for r in rows.values() if "costs" in r]
    if len(long)!=20 or len(rows)!=80:
        raise ValueError("样本数量变化")
    totals = {field:sum(r["costs"][field] for r in long) for field in long[0]["costs"]}
    budgets = Counter(f'{r["kind"]} {r["requested"]}->{r["actual"]}' for r in rows.values())
    return dict(encoding="cl100k_base", source="trial/cases.json", candidate="trial/c.json",
                invocation="python -B -X utf8 review.py + 实际参数，标准输出按 LF；调用、信号和输出分别计量",
                scope="单题计一次信号，已持文件不重复收费。重传情景仅追加原受控段，排除前后域外文字。",
                padding_each_side=len(PADDING), plans_equal=len(long), checked=len(rows),
                differences=[k for k,r in rows.items() if not r["matches"]], budgets=dict(budgets),
                stopped=sum(bool(r["stopped"]) for r in rows.values()), totals=totals,
                mean={k:v/len(long) for k,v in totals.items()}, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true")
    path = DATA/"long-cost.json"
    results = compare()
    if parser.parse_args().save:
        with path.open("x",encoding="utf8",newline="\n") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
    elif results != json.loads(path.read_text("utf8")):
        raise ValueError("长文实测与存档不一致")
    print(json.dumps({k:v for k,v in results.items() if k!="rows"},ensure_ascii=False))
