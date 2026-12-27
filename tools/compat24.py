"""复查 V1.0 至 V2.3.0。仅在临时副本追加。"""
from pathlib import Path
import sys
import json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compat23 as prior
from replay_v21 import encoder

DATA=prior.ROOT/"tests/v24eval"


def check():
    frozen=json.loads((DATA/"baseline.json").read_bytes())
    release=json.loads((prior.DATA/"release.json").read_bytes())
    prior.require(frozen["sha256"]==release["sources"]["workspace"]["sha256"], "原始版本不符")
    legacy=prior.verify()
    folder=DATA/"origin"
    snapshot=prior.inventory(folder)
    case, commands = next(iter(frozen["ledger"].items()))
    extra=frozen["extra"][case]
    prior.require(commands.keys()==prior.COMMANDS and extra.keys()==prior.EXTRA, "V2.3.0 命令不全")
    encode=encoder()
    try:
        _,new=prior.run_case((folder,case,commands,extra), lambda s:len(encode(s)))
    finally:
        prior.require(prior.inventory(folder)==snapshot,"原生台账变化")
    return dict(groups=legacy["groups"]+1, history=legacy["history"]+len(commands),
                extra=legacy["extra"]+len(extra), appended=legacy["appended"]+1,
                cases={**legacy["cases"],case:new}, evidence=legacy["evidence"])


if __name__=="__main__":
    print(json.dumps(check(),ensure_ascii=False))
