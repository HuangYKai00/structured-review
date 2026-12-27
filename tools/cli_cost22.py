"""保留真实 CLI 全量短包计费，分开核算盲测展示行和未裁剪 JSON。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import packet_v22 as packet
from eval_v212 import encoder
from fixed_v213 import same
from packet_v212 import read
from source_model import parse_source


def measure(count):
    cli = ROOT/"structured-review/scripts/review.py"
    cases = read("cases",packet.STRESS)
    rows = {}
    with TemporaryDirectory() as tmp:
        source = Path(tmp)/"流程.txt"
        for case in cases:
            target,watch = packet.prior.goal(case)
            source.write_text(case["source"], encoding="utf8")
            cmd = [sys.executable,"-B","-X","utf8",str(cli),"paths",source.name,
                   "--source-text","--target",target,"--max-steps","24"]
            for variable in watch:
                cmd.extend(["--observe",variable])
            cmd.append("--brief")
            out = subprocess.run(cmd,cwd=tmp,capture_output=True,check=True,timeout=12,encoding="utf8").stdout
            parsed = json.loads(out)
            model = parse_source(case["source"])
            full = packet.prior.generate_paths(model,target=target,observe=watch,max_steps=24)
            same(packet.prior.restore_brief(model,parsed),full,"本地 CLI 完整回放")
            rows[case["id"]] = count(out)
    totals = read("result",packet.DATA)["arms"]["t"]["summary"]["totals"]
    # 固定同一答卷和审查输入，将展示增量换成三轮独立读取的完整 JSON。
    raw = (totals["review"]+totals["answer"]+3*sum(rows.values()))/36
    return dict(cli=rows,per_case=sum(rows.values())/12,full_json_estimate=raw)


if __name__ == "__main__":
    encode = encoder()
    stats = measure(lambda s:len(encode(s)))
    same(stats,read("cli-cost",packet.DATA),"CLI 计费")
    print(json.dumps(stats,ensure_ascii=False,indent=2))
