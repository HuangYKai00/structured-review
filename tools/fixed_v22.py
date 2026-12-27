"""V2.2 固定题。只替换实际读取的技能资源。"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixed_v213 as prior

DATA = prior.DATA.parent / "v22eval"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", choices=[a+n for a in "fg" for n in "123"])
    print(prior.packet(parser.parse_args().key, DATA), end="")
