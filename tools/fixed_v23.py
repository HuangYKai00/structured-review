"""T78 固定题包，保留旧版题目、顺序和对齐方式。"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixed_v213 import packet

DATA = Path(__file__).resolve().parents[1]/"tests/v23eval/v2.3.0/final"

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key", choices=[a+n for a in "fg" for n in "123"])
    print(packet(p.parse_args().key, DATA),end="")
