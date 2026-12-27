"""仅手动运行。用本机已配置的 Codex CLI 对合成请求做只读路由抽测。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from build_eval import DATA, read


def probe(case):
    prompt = case["prompt"] + (
        "\n只读无头，用中文简答。若有适用技能按正常规则读取其入口和必要指南，"
        "不要修改文件、联网、打开前台或运行产品。末行报告实际使用的技能名，未用则写无。")
    with TemporaryDirectory(prefix="sr-route-") as cwd:
        cmd = [shutil.which("codex.cmd") or "codex", "exec", "--ephemeral", "--skip-git-repo-check",
               "--sandbox", "read-only", "--no-read-memories", "--no-subagents", "--web-search",
               "disabled", "--json", "-"]
        result = subprocess.run(cmd, cwd=cwd, input=prompt, capture_output=True, encoding="utf8",
                                errors="replace", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            sys.exit(f"Codex CLI 退出码 {result.returncode}，{result.stderr[-450:]}")
        events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        items = [e["item"] for e in events if e.get("type") == "item.completed"]
        messages = [item.get("text") for item in items if item["type"] == "agent_message"]
        if not messages:
            sys.exit("无模型回复，不能判定触发")
        reads = [i.get("command", "") for i in items if i["type"] == "command_execution"]
        return dict(id=case["id"], response=messages[-1], commands=reads,
                    temporary_files=[p.name for p in Path(cwd).iterdir()])


if __name__ == "__main__":
    for key in sys.argv[1:]:
        case = next(c for c in read("cases") if c["id"] == key)
        path = DATA / f"route-{key}.json"
        if path.exists():
            sys.exit(f"已存在 {path.name}，不覆盖")
        row = probe(case)
        path.write_text(json.dumps(row, ensure_ascii=False, indent=2), "utf8")
        print(key, row["response"][-120:], len(row["commands"]), row["temporary_files"], flush=True)
