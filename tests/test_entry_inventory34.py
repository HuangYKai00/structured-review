"""R34 入口盘点契约，测试数据均为临时合成文本。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "structured-review"
sys.path.insert(0, str(SKILL / "scripts"))
from entry_inventory import inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def scan(self, sources, **opts):
        for name, content in sources.items():
            (self.root / name).write_text(content, encoding="utf8")
        return inventory(self.root, dict(paths=list(sources), **opts), None)

    def named(self, out):
        return {v["name"]: k for k, v in out["evidence"].items()}

    def test_python_read_only_calls(self):
        out = self.scan({"a.py": "raise RuntimeError()\ndef save():\n store.write(1)\n"
                         "async def post():\n save()\n\ndef retry():\n save()\n"})
        ids = self.named(out)
        self.assertEqual(out["evidence"][ids["save"]]["line"], 2)
        self.assertEqual(set(out["evidence"][ids["save"]]["callers"]), {ids["post"], ids["retry"]})
        self.assertIn("write", [v["kind"] for v in out["evidence"].values()])
        self.assertFalse(out["executed"])
        self.assertTrue(all("/" not in x for x in out["entries"]))

    def test_frontend_and_document(self):
        d = {"x.ts": "export function commit(x: string) { localStorage.setItem('a', x); }\n"
             "const submit = (x: string) => commit(x);",
             "y.js": "button.addEventListener('click',submit);\n// function fake() {}\n"
             "function retry() { commit('again'); }\nwindow.addEventListener(kind, listener);",
             "z.html": '<button data-act="submit">提交</button>',
             "spec.md": "FR-02 保存失败必须允许重试"}
        out = self.scan(d)
        ids = self.named(out)
        self.assertNotIn("fake", ids)
        self.assertIn("FR-02", ids)
        self.assertTrue({"write","dispatch","requirement"} <= {v["kind"] for v in out["evidence"].values()})
        # submit 同时是页面事件名和函数名，不能按字符串丢掉其中一项。
        functions = {v["name"]: k for k, v in out["evidence"].items() if v["kind"] == "function"}
        self.assertEqual(set(out["evidence"][functions["commit"]]["callers"]),
                         {functions["submit"], functions["retry"]})
        self.assertEqual(out["evidence"][functions["submit"]]["callers"], [ids["click"]])
        self.assertTrue(out["gaps"])
        self.assertEqual(out, self.scan(dict(reversed(list(d.items())))))

    def test_diff_stable_after_line_change(self):
        before = self.scan({"m.js":"function a(){}\nfunction b(){}"})
        after = self.scan({"m.js":"\nfunction b(){}\nfunction c(){}"}, previous=before["entries"])
        self.assertNotEqual(before["version"], after["version"])
        self.assertEqual(after["removed"], [self.named(before)["a"]])
        self.assertEqual(after["added"], [self.named(after)["c"]])
        self.assertTrue(after["gaps"])

    def test_class_methods(self):
        out = self.scan({"a.ts":"class Form {\n commit(x: number) { this.total += x; }\n"
                         " retry() { this.commit(3); }\n if (ok) { }\n}"})
        ids = self.named(out)
        self.assertNotIn("if",ids)
        self.assertEqual(out["evidence"][ids["commit"]]["callers"], [ids["retry"]])
        self.assertEqual(out["evidence"][ids[".total"]]["callers"], [ids["commit"]])

    def test_unparsed_is_not_full_coverage(self):
        for name, text in [("x.py","if"), ("x.wtf","?"), ("empty.js",""), ("empty.md","无编号")]:
            result = self.scan({name:text})
            self.assertTrue(result["gaps"])
            self.assertFalse(result["executed"])

    def test_bounds(self):
        for text in ("z" * 2_100_000, "def f(): pass\n"*4100):
            with self.assertRaises(ValueError):
                self.scan({"x.py":text})

    def test_bad_path(self):
        (self.root / "a.js").write_text("let x")
        for paths in ([], [None], ["../secret"], ["."], ["a.js", "./a.js"],
                      ["reviews/archive.py"], [".git/index"], ["x.py:more"], ["NUL.py"]):
            with self.assertRaises(ValueError):
                inventory(self.root, {"paths": paths}, None)
        with self.assertRaisesRegex(ValueError, "exclude"):
            inventory(self.root, {"paths":["a.js"]}, {"exclude":["A.js"]})

    def test_previous(self):
        for previous in (None, "A", ["x","x"], ["x/y"], [" "]):
            with self.assertRaises(ValueError):
                self.scan({"x.py":"pass"},previous=previous)

    def test_doc_example(self):
        text = (SKILL / "references/entry-inventory.md").read_text("utf8")
        req = json.loads(text.split("```json")[1].split("```")[0])
        for filename in req["paths"]:
            p = self.root / filename
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("function save() {}", encoding="utf8")
        self.assertTrue(inventory(self.root, req, None)["entries"])
