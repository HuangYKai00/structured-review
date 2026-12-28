"""从已核实的一条路径找出同约束下还没查的组合。"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "structured-review/scripts"))
import review


class SweepTests(unittest.TestCase):
    def command(self, data):
        out = StringIO()
        with patch("sys.argv", ["review.py", "sweep", "-"]), patch(
            "sys.stdin", StringIO(json.dumps(data))
        ), redirect_stdout(out):
            review.main()
        return json.loads(out.getvalue())

    def test_same_contract_across_components(self):
        view = self.command(dict(entries=["台账", "标签", "收藏"], probes=["旧页", "写入失败"],
                                 checked=[["台账", "旧页", "T-01 旧页未覆盖新备注"],
                                          ["台账", "写入失败", "T-02 重试前未发布"]]))
        self.assertEqual(view["remaining"], {"旧页": ["标签", "收藏"], "写入失败": ["标签", "收藏"]})
        self.assertEqual((view["checked"], view["total"]), (2, 6))
        self.assertFalse(view["executed"])
        self.assertNotIn("verdict", view)

    def test_partial_matrix_and_custom_probe(self):
        data = dict(entries=["关联", "解绑"], probes=["确认后换对象"],
                    checked=[["关联", "确认后换对象", "确认后换编号，未提交"]])
        self.assertEqual(self.command(data)["remaining"], {"确认后换对象": ["解绑"]})
        data["checked"].append(["解绑", "确认后换对象", "换对象仍写入，F-008"])
        self.assertEqual(self.command(data)["remaining"], {})
        self.assertNotIn("verdict", self.command(data))

    def test_no_silent_coverage(self):
        for extra in [dict(entries=[]), dict(entries=["A", "A "]), dict(probes="风险"),
                      dict(checked=[["B", "异常", "观察值"]]), dict(checked=[["A", "异常", "通过"]]),
                      dict(checked=[["A", "异常", "证据一"], ["A", "异常", "证据二"]]),
                      dict(checked=[["A", "异常"]]), dict(checked=None), dict(chcked=[])]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.command({"entries": ["A"], "probes": ["异常"], **extra})

    def test_read_only_file_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "matrix.json"
            path.write_text('{"entries":["原库","共享库"],"probes":["重载"]}', "utf8")
            with patch("sys.argv", ["review.py", "sweep", path.name]):
                args = review.parse_args()
            self.assertEqual(review.run(root, args)["remaining"], {"重载": ["原库", "共享库"]})
            self.assertEqual(list(root.iterdir()), [path])
            (root / ".structured-review.json").write_text('{"version":1,"exclude":["matrix.json"]}', "utf8")
            with self.assertRaises(ValueError):
                review.run(root, args)

    def test_example_and_limits(self):
        text = (ROOT / "structured-review/references/sweep.md").read_text("utf8")
        data = json.loads(text.split("```json")[1].split("```")[0])
        view = self.command(data)
        self.assertEqual(sum(map(len, view["remaining"].values())), 5)
        for value in ["PENDING", "未验证。", "未测", "excluded"]:
            data["checked"][0][-1] = value
            with self.assertRaises(ValueError):
                self.command(data)
        with self.assertRaisesRegex(ValueError, "分组"):
            self.command(dict(entries=list(map(str, range(65))), probes=list(map(str, range(65)))))
