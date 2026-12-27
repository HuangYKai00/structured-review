"""只在开发环境测量标准库回归进程内的脚本分支。子进程和浏览器不计。"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


def collect(root):
    import coverage
    original = Path.cwd()
    try:
        os.chdir(root)
        with tempfile.TemporaryDirectory() as temp:
            meter = coverage.Coverage(branch=True, source=["structured-review/scripts"],
                                      config_file=False, data_file=None)
            with meter.collect():
                tests = unittest.TestLoader().discover("tests")
                result = unittest.TextTestRunner(verbosity=0).run(tests)
            if not result.wasSuccessful():
                raise SystemExit(1)
            path = Path(temp) / "branches.json"
            meter.json_report(outfile=str(path))
            report = json.loads(path.read_bytes())
            per_file = {Path(k).name: v["summary"] for k,v in report["files"].items()}
            return dict(coverage=coverage.__version__,python=sys.version.split()[0], tests=result.testsRun,
                        scope="unittest 主进程，限 structured-review/scripts",
                        totals=report["totals"], files=per_file)
    finally:
        os.chdir(original)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.cwd())
    p.add_argument("--deps",type=Path)
    p.add_argument("--output",type=Path)
    args = p.parse_args()
    if args.deps:
        sys.path.insert(0,str(args.deps.resolve()))
    measured = collect(args.root.resolve())
    print(json.dumps(measured["totals"], ensure_ascii=False))
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as file:
            print(json.dumps(measured,ensure_ascii=False,indent=2),file=file)
