"""仓库回归直接发现安装包中的同一套契约测试。"""
from pathlib import Path
import unittest


def load_tests(loader, tests, pattern):
    folder = Path(__file__).resolve().parents[1] / "structured-review/tests"
    suite = unittest.TestLoader().discover(str(folder))
    if not suite.countTestCases():
        raise RuntimeError("技能包缺少契约测试")
    return suite
