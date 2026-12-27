"""独立证据复核表。空表只报告待复核，不能用自动结果冒充人工签核。"""
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packet_v21 import CASES, DATA


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(form, gold):
    ids = {c["id"] for c in CASES}
    check(set(gold) == ids, "题号与标注不匹配")
    fields = {"id", "grade", "origin", "environment", "basis"}
    check(isinstance(form, dict) and set(form) == {"reviewer", "date", "items"}, "表头不完整")
    check(all(isinstance(form[k], str) for k in ("reviewer", "date")), "签核格式有误")
    items = form["items"]
    check(isinstance(items, list) and len(items) == len(ids), "复核行数错误")
    done, conflicts = [], {}
    for row in items:
        check(isinstance(row, dict) and set(row) == fields and
              all(isinstance(s, str) for s in row.values()), "行格式有误")
        key = row["id"]
        check(key in ids, "未知或重复的题号 " + key)
        ids.remove(key)
        grade, origin, env = [row[k].strip() for k in ("grade","origin","environment")]
        if not any((grade, origin, env, row["basis"].strip())):
            continue
        check(bool(row["basis"].strip()) and grade in ("-", "E1", "E2", "E3"), "须有依据和等级")
        if grade == "E3":
            check(origin in ("所给记录", "本轮实测") and env not in ("", "-"), "实测缺来源或环境")
        else:
            check(origin == ("静态" if grade == "E2" else "-") and env == "-", "非实测来源或环境无效")
        done.append(key)
        expected = [gold[key][n] for n in (2, 4, 5)]
        if [grade, origin, env] != expected:
            conflicts[key] = dict(expected=expected, observed=[grade, origin, env])
    if done:
        check(form["reviewer"].strip() and date.fromisoformat(form["date"]), "缺复核人或日期")
    return dict(reviewed=len(done), pending=sorted(set(gold)-set(done)), conflicts=conflicts,
                complete=len(done)==len(gold) and not conflicts)


def status():
    def read(path):
        return json.loads((DATA / "final/labels" / path).read_text("utf8"))
    return validate(read("review.json"), read("gold.json"))


if __name__ == "__main__":
    print(json.dumps(status(), ensure_ascii=False, indent=2))
