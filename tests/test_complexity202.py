"""T40 的语法计数、函数边界、最近秩及冻结基线。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from complexity import functions, measure, summarize


class Complexity202(unittest.TestCase):
    def test_control_flow(self):
        rows = functions("""
def run(a, b, c):
    try:
        if a and b and c or b:
            return a if c else b
        elif c:
            for x in a:
                while x:
                    break
    except ValueError:
        return 0
    except TypeError:
        return 1
    finally:
        pass
""", "sample.py")
        # 基数 1，if/elif 2，短路 3，条件表达式 1，循环 2，异常 2。
        self.assertEqual(rows[0]["complexity"], 11)

    def test_independent_scopes(self):
        rows = functions("""
class Sample:
    async def run(self, seq):
        async for item in seq:
            def nested(xs):
                return [x for row in xs if row for x in row if x and x.valid]
            yield lambda v: v if item else 0
""", "sample.py")
        self.assertEqual([r["complexity"] for r in rows], [2, 6, 2])
        self.assertEqual(rows[1]["name"], "Sample.run.nested")
        self.assertTrue(rows[2]["name"].startswith("Sample.run.<lambda@"))

    def test_match_guard_and_default(self):
        rows = functions("""
def inspect(value):
    match value:
        case 1 if value:
            return True
        case _:
            return False
""", "sample.py")
        self.assertEqual(rows[0]["complexity"], 3)

    def test_nearest_rank(self):
        rows = [{"complexity": n} for n in range(20, 0, -1)]
        self.assertEqual(summarize(rows), dict(functions=20, max=20, mean=10.5, p95=19, over_10=10))
        with self.assertRaises(ValueError):
            summarize([])

    def test_scans_only_scripts_without_running_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tests").mkdir()
            (root / "test_unused.py").write_text("bad(", encoding="utf8")
            (root / "tests/example.py").write_text("bad(", encoding="utf8")
            (root / "valid.py").write_text("raise RuntimeError\ndef f(): pass\n", encoding="utf8")
            actual = measure(root)
            self.assertEqual(list(actual["sources"]), ["valid.py"])
            self.assertEqual(actual["summary"]["max"], 1)

    def test_frozen_summary(self):
        old = json.loads((TOOLS / "complexity-v2.0.1.json").read_text("utf8"))
        self.assertEqual(summarize(old["functions"]), old["summary"])
        self.assertEqual(old["summary"], dict(functions=132, max=26, mean=6.811, p95=18, over_10=26))
