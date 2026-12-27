"""事后分析 B、D 的有效反例是否与同一轮候选链前缀一致。只用作描述，不改变预置评分。"""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cases_v212 as ref
import model_v212 as models
import packet_v212 as packet


def compare(folder):
    labels = packet.read("labels/gold", folder)
    rounds = {}
    for n in "123":
        plans = packet.read("paths/" + n, folder)
        cases = {k for k in plans if labels[k]["shortest"]}
        visible = {}
        for k in sorted(cases):
            label = labels[k]
            prefixes = {"".join(chain[:i + 1])
                        for chain in plans[k].get("packed", {}).get("paths", [])
                        for i, edge in enumerate(chain) if edge == label["target"]}
            visible[k] = {chain for chain in prefixes if ref.replay(label, chain)}
        results = {"available": [k for k, paths in visible.items() if paths]}
        for arm in "bd":
            raw = models.split_lines(models.answer(arm + n, folder), labels)
            hits = []
            for k, paths in visible.items():
                row = raw.get(k, "").split("|")
                if len(row) == 5 and row[1] == labels[k]["level"] and row[4] in paths:
                    hits.append(k)
            results[arm] = hits
        rounds[n] = results
    return rounds


def collect():
    return {"holdout": compare(packet.DATA), "stress": compare(packet.DATA / "stress")}


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2))
