"""T76 公开盲测入口，只读取已冻结的公开材料。"""
import argparse
import hashlib
import json
from pathlib import Path
import random

DATA = Path(__file__).resolve().parents[1] / "tests/v23eval/trial"
KEYS = [a + n for a in "abcd" for n in "123"]


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def read(name):
    return json.loads((DATA / f"{name}.json").read_text("utf8"))


def order(key, batch):
    if key not in KEYS or batch not in (1, 2):
        raise ValueError("题组无效")
    rows = read("cases")
    random.Random(2300 + int(key[1])).shuffle(rows)
    return rows[60 * (batch - 1):60 * batch]


def packet(key, batch, verify=True):
    plans = {} if key[0] == "a" else read(key[0])
    lines = [read("guide")]
    for row in order(key, batch):
        k = row["id"]
        text = k + " " + row["source"] + row["rule"]
        if k in plans:
            text += " 候选" + plans[k]["view"]
        lines.append(text)
    result = "\n".join(lines) + "\n"
    if verify and digest(result) != read("freeze_" + key[0])["packets"][key + str(batch)]:
        raise ValueError("题包已改变")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", choices=KEYS)
    parser.add_argument("batch", type=int, choices=[1, 2])
    args = parser.parse_args()
    print(packet(args.key, args.batch), end="")
