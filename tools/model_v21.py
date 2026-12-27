"""将原文抽取答卷逐题交给真实 paths CLI。命令无台账，资料经标准输入传入。"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet_v21 import DATA

SKILL = DATA.parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from model import parse_model
from model_pack import unpack_model
from path_pack import unpack_paths


def tables(text):
    pairs = re.split(r"(?m)^@(\d\d)[ \t]*\n", text)
    if pairs[0].strip() or len(pairs) != 13 or set(pairs[1::2]) != {f"{i:02d}" for i in range(1, 7)}:
        raise ValueError("提取题号重复或缺失")
    return {k: body.strip() + "\n" for k, body in zip(pairs[1::2], pairs[2::2])}


def extraction():
    return tables((DATA / "outputs/x1.txt").read_text("utf8"))


def options(key):
    return ("paths", "-", "--packed", *{"05": ("--max-steps", "2"), "06": ("--max-paths", "1")}.get(key, ()))


def run(cli=SKILL / "scripts/review.py"):
    results = {}
    with tempfile.TemporaryDirectory(prefix="状态模型 ") as folder:
        for key, table in sorted(extraction().items()):
            out = subprocess.run([sys.executable, "-B", "-X", "utf8", cli, *options(key)],
                                 input=table, capture_output=True, cwd=folder, timeout=12,
                                 encoding="utf8", check=True).stdout
            data = json.loads(out)
            model = parse_model(table)
            if unpack_model(data["dictionary"]) != model or unpack_paths(model, data)["summary"]["executed"]:
                raise ValueError("模型或计划不符 " + key)
            results[key] = out
        if list(Path(folder).iterdir()):
            raise ValueError("生成路径写入了项目")
    return results


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
