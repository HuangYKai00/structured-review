"""核验精简命令往返、旧 CLI 文本及 T46 成本。只读取项目与冻结台账。"""
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import context_cost as cost
import eval_v203 as review
from model import missing_mappings, normalize, parse_model
from model_pack import unpack_model
from path_pack import unpack_paths


def verify(actual, expected, label, version="2.0.2"):
    pair = [cost.count(actual), hashlib.sha256(actual.encode()).hexdigest()]
    if pair != expected:
        raise ValueError(f"{label} 的输出与 V{version} 不一致")


def check_ledger(base):
    result = {}
    for version, case in cost.SAMPLES:
        if version == "v2.0.3":
            continue  # 此组在 V2.1 才纳入比较。
        folder = cost.FIXTURES / version
        for name, expected in base[case].items():
            args = ("F-001",) if name == "issue" else ()
            text = cost.cli(folder, name, case, *args)
            verify(text, expected, f"{case} {name}")
        result[case] = len(base[case])
    return result


def command_tokens(raw, base):
    def run(command, *args):
        return cost.cli(cost.ROOT, command, "-", *args, data=raw)

    original = {k:run(k) for k in ("model","paths")}
    original["compact"] = run("paths","--compact")
    for key, text in original.items():
        verify(text, base[key], key)
    dictionary = run("model","--packed")
    bundled = run("paths","--packed")
    reuse = run("paths","--packed","--known-model",json.loads(dictionary)["key"])
    model = unpack_model(json.loads(dictionary))
    assert model == normalize(raw)
    assert json.loads(bundled) == review.bundled(raw)
    for value in (bundled, reuse):
        plan = unpack_paths(model, json.loads(value))
        assert dict(plan, model=model, mapping=missing_mappings(model)) == json.loads(original["paths"])
    texts = dict(original, packed_model=dictionary, packed_paths=reuse, bundled=bundled)
    return {k:cost.count(s) for k,s in texts.items()}


def benchmark():
    base = review.read("baseline")
    ledger = check_ledger(base["ledger"])
    cases = review.old.read("cases")
    commands = {c["id"]:command_tokens(c["model"], base["cli"][c["id"]]) for c in cases}
    totals = {key:sum(row[key] for row in commands.values()) for key in commands["01"]}
    source = parse_model((review.old.DATA / "example.md").read_text("utf8"))
    example = command_tokens(source, base["cli"]["example"])
    models = [c["model"] for c in cases]
    model_input = sum(cost.count(review.old.brief(m)) for m in models)
    short_input = sum(cost.count(review.old.brief(review.bundled(m)["dictionary"])) for m in models)
    return dict(encoding=cost.ENC.name, ledger_checks=ledger, input=dict(raw=model_input, packed=short_input),
                commands=commands, totals=totals, example=example)


if __name__ == "__main__":
    cache = Path.home() / "AppData/Local/CodexSkillTools/tiktoken"
    if cache.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(cache))
    cost.ENC = cost.tiktoken.get_encoding("cl100k_base")
    print(json.dumps(benchmark(), ensure_ascii=False, indent=2))
