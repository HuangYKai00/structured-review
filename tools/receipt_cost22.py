"""短回执与旧输出的 cl100k_base 对照。原台账只读，写入对照限临时目录。"""
import contextlib
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"structured-review/scripts"))
sys.path.insert(0,str(ROOT/"tools"))
import context_cost as cost
import review
from fixed_v213 import same


def sample(folder, case, count):
    full = cost.cli(folder,"show",case)
    short = cost.cli(folder,"receipt",case)
    left,right = json.loads(full),json.loads(short)
    for k in ("phase","stop","revision","missing_input"):
        same(left.get(k),right.get(k),case+" "+k)
    same(left["verdict"],right.get("original_verdict",right["verdict"]),case+" 原判")
    same(right["recorded"],True,case+" 已记录")
    return dict(show=count(full),receipt=count(short),
                summary=count(cost.cli(folder,"summary",case)))


def write_cost(folder,count):
    row = json.loads((folder/"reviews/large/R000001.json").read_bytes())
    data = json.dumps(row["request"],ensure_ascii=False)
    def call(action,short):
        args = ["review.py",action,"trial","-"] + (["--receipt"] if short else [])
        with patch("sys.argv",args),patch("sys.stdin",StringIO(data)),contextlib.redirect_stdout(StringIO()) as out:
            review.main()
        return out.getvalue()
    original = Path.cwd()
    try:
        os.chdir(folder)
        with patch("ledger.datetime") as clock:
            clock.now.return_value.isoformat.return_value = row["time"]
            preview = call("preview",False)
            receipt = call("preview",True)
            full = call("record",False)
            replay = cost.cli(folder,"receipt","trial")
            same(json.loads(replay),dict(json.loads(receipt),recorded=True),"回执与写入")
            saved = json.loads(full)
            checksum = saved.pop("checksum")
            same(review.digest(saved),checksum,"本轮摘要")
            same(saved.pop("previous"),review.digest({}),"首轮前序")
            same(json.loads(preview),saved,"预演与写入")
            return dict(preview=count(preview),short_preview=count(receipt),record=count(full),short_record=count(replay))
    finally:
        os.chdir(original)


def collect(count,version="v2.1.3"):
    result = {}
    ceiling = tuple(map(int,version[1:].split(".")))
    for directory in sorted(cost.FIXTURES.glob("v*/**/reviews/*")):
        tag = directory.relative_to(cost.FIXTURES).parts[0]
        if directory.is_dir() and tuple(map(int,tag[1:].split("."))) <= ceiling:
            result[directory.name] = sample(directory.parent.parent,directory.name,count)
    same(len(result),14,"完整台账组数")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        cost.large_sample(folder)
        result["large"] = sample(folder,"large",count)
        writes = write_cost(folder,count)
    return dict(queries=result,writes=writes)
