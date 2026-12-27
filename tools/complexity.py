"""按函数统计 scripts 的 AST 圈复杂度，独立于 Plugin Eval 的文件级估算。"""
import argparse
import ast
import hashlib
import json
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "structured-review/scripts"


def decisions(node):
    """每个分支、循环、异常处理、推导过滤、布尔短路各加一。"""
    if isinstance(node, ast.BoolOp):
        return len(node.values) - 1
    if isinstance(node, ast.comprehension):
        return 1 + len(node.ifs)
    if isinstance(node, ast.match_case):
        default = isinstance(node.pattern, ast.MatchAs) and node.pattern.pattern is None
        return int(not default) + int(node.guard is not None)
    return int(isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor,
                                 ast.While, ast.ExceptHandler, ast.Assert)))


def functions(source, filename):
    """定义体独立计数，跳过签名和装饰器，不把嵌套函数的分支算进外层。"""
    rows = []

    def visit(node, scope="", owner=None):
        if isinstance(node, ast.ClassDef):
            scope, owner = scope + node.name + ".", None
            children = node.body
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            name = scope + getattr(node, "name", f"<lambda@{node.col_offset}>")
            owner = dict(file=filename, line=node.lineno, name=name, complexity=1)
            rows.append(owner)
            scope = name + "."
            children = [node.body] if isinstance(node, ast.Lambda) else node.body
        else:
            if owner is not None:
                owner["complexity"] += decisions(node)
            children = ast.iter_child_nodes(node)
        for child in children:
            visit(child, scope, owner)

    visit(ast.parse(source, filename))
    return rows


def summarize(rows):
    values = sorted(row["complexity"] for row in rows)
    n = len(values)
    if not n:
        raise ValueError("未找到可计量的 Python 函数")
    # 最近秩法，取至少覆盖 95% 函数的最小分值。
    return dict(functions=n, max=values[-1], mean=round(sum(values) / n, 3),
                p95=values[(95 * n - 1) // 100], over_10=sum(v > 10 for v in values))


def measure(folder=SCRIPTS):
    rows, sources = [], {}
    for path in sorted(folder.rglob("*.py")):
        relative = path.relative_to(folder)
        if "tests" in relative.parts or path.name.startswith("test_"):
            continue
        filename = relative.as_posix()
        source = path.read_text("utf-8-sig")
        sources[filename] = hashlib.sha256(source.encode()).hexdigest()
        rows.extend(functions(source, filename))
    rows.sort(key=lambda r: (-r["complexity"], r["file"], r["line"]))
    return dict(summary=summarize(rows), sources=sources, functions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scripts", type=Path, default=SCRIPTS, help="待测脚本目录")
    parser.add_argument("--json", action="store_true", help="含逐函数分数和统一换行后的源码摘要")
    args = parser.parse_args()
    result = measure(args.scripts)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("函数数 {functions}，最大 {max}，均值 {mean}，P95 {p95}，超过 10 的函数 {over_10}".format(
            **result["summary"]))
        for row in result["functions"][:12]:
            print("{complexity:3}  {file}:{line}  {name}".format(**row))
