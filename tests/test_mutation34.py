"""仅对测试内固定的小函数运行隔离变异。"""
from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"structured-review/scripts"))
from mutation_check import mutation


class MutationTest(unittest.TestCase):
    def setUp(self):
        self.spec = dict(source="def allowed(n):\n    return n > 0\n",
                         before="n > 0", after="n >= 0", checks=["正常", "边界"])

    def execute(self, boundary):
        plan = mutation(self.spec)
        with tempfile.TemporaryDirectory() as folder:
            for label, source in (("baseline", self.spec["source"]), ("mutant", plan["source"])):
                path = Path(folder) / (label + ".py")
                path.write_bytes(source.encode())
                module = importlib.util.spec_from_file_location(label, path)
                subject = importlib.util.module_from_spec(module)
                module.loader.exec_module(subject)
                results = {}
                for key, inp, wanted in (("正常", 1, True), ("边界", boundary, False)):
                    value = subject.allowed(inp)
                    results[key] = dict(status="pass" if value is wanted else "fail",
                                        evidence=f"allowed({inp})={value}")
                self.spec[label] = dict(plan=plan["plan"], version=sha256(path.read_bytes()).hexdigest(),
                                        results=results)
        return mutation(self.spec)

    def test_killed(self):
        out = self.execute(0)
        self.assertEqual(out["status"], "检出")
        self.assertEqual(out["detected"], ["边界"])
        self.assertFalse(out["executed"])

    def test_survived(self):
        out = self.execute(-1)
        self.assertEqual(out["status"], "存活")
        self.assertEqual(out["equivalence"], "待核")
        self.spec["equivalence"] = dict(plan=out["plan"], decision="different", evidence="零值判断已改变")
        self.assertEqual(mutation(self.spec)["equivalence"], "有据不等价")

    def test_conflict(self):
        out = self.execute(0)
        self.spec["equivalence"] = dict(plan=out["plan"], decision="equivalent", evidence="条件取值相同")
        with self.assertRaises(ValueError):
            mutation(self.spec)

    def test_missing_and_error(self):
        self.assertEqual(mutation(self.spec)["status"], "未测")
        self.execute(-1)
        self.spec["mutant"]["results"].pop("边界")
        self.assertEqual(mutation(self.spec)["status"], "未测")
        row = self.spec["baseline"]["results"]["正常"]
        row.update(status="error", evidence="初始化超时")
        self.assertEqual(mutation(self.spec)["status"], "夹具错误")
        row.update(status="fail", evidence="原版断言失败")
        self.assertEqual(mutation(self.spec)["status"], "基准失败")

    def test_drift(self):
        self.execute(-1)
        for key in ("version","plan"):
            data = deepcopy(self.spec)
            data["mutant"][key] = "另一版"
            with self.assertRaises(ValueError):
                mutation(data)

    def test_scope(self):
        for patch in (dict(before="n"), dict(before="不存在"), dict(checks=[]),
                      dict(after="n > 0"),dict(command="run")):
            with self.assertRaises(ValueError):
                mutation(dict(self.spec, **patch))
