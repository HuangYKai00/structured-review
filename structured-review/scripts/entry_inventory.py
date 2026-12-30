"""在指定文件中提取可追溯的候选入口。只读文本，不导入项目。"""
import ast
from collections import Counter, defaultdict
import hashlib
from pathlib import PureWindowsPath
import re
import stat

from project_rules import path_conflicts
from snapshot import SKIP, digest, local, require

WRITES = {"setItem", "removeItem", "write", "write_text", "write_bytes", "save", "commit",
          "insert", "update", "delete", "put", "persist", "writeFile", "writeFileSync"}
EVENTS = {"on", "bind", "addEventListener", "add_listener", "route", "subscribe"}
FRONT = {".js", ".jsx", ".ts", ".tsx", ".cjs", ".mjs", ".vue", ".html", ".htm", ".svelte"}
DOC = re.compile(r"\b(?:FR|NFR|AC|SC|REQ|US)[-_]?\d+\b|必须|不得|应当|\b(?:MUST|SHALL)\b", re.I)
DECL = re.compile(r"(?:\bfunction\s+\*?|\b(?:const|var|let)\s+)([\w$]+)"
                  r"(?=\s*(?:[(<]|=\s*(?:async\s+)?(?:function|\([^)]{0,256}\)\s*(?::[^=]{1,80})?=>|\w+\s*=>)))")
ACTION = re.compile(r"""(?:\bcase\s+|data-(?:act|ledger|life|ingest|action)\s*=\s*|\bon\w+\s*=\s*)['"]([^'"]{1,100})['"]""")
CALL = re.compile(r"(?<![\w$])([\w$]+)\s*\(")
ASSIGN = re.compile(r"(?:\bthis\.([\w$]+)|\.(innerHTML|textContent|value|state|checked|disabled))\s*(?:[+*/?-]?=)(?!=|>)")
METHOD = re.compile(r"^\s*(?:(?:async|static|get|set|public|private|protected)\s+){0,3}"
                    r"(?!(?:if|switch|while|for|catch|with)\b)([\w$]+)\s*\([^()]{0,400}\)\s*(?::[^{}]{1,80})?\{")
LIMIT = 2_097_152


def _paths(root, paths, rules):
    require(isinstance(paths, list) and 1 <= len(paths) <= 128, "需指定 1 至 128 个文件")
    require(all(isinstance(p, str) and p.strip() for p in paths), "文件名须为非空字符串")
    conflicts = path_conflicts(rules, paths)
    require(not conflicts, "；".join(conflicts))
    result = {}
    for p in paths:
        path = _checked(root, p)
        name = path.relative_to(root).as_posix()
        require(name.casefold() not in result, "文件路径重复")
        result[name.casefold()] = (name, path)
    return sorted(result.values())


def _checked(root, p):
    require(not re.search(r'[:*?"<>|\x00-\x1f]', p), "文件名含无效字符")
    windows = PureWindowsPath(p)
    require(not windows.anchor and windows.parts, "须为项目内文件")
    for part in windows.parts:
        require(part.casefold() not in SKIP and not part.endswith((" ", ".")), "路径越界或保留")
        require(not PureWindowsPath(part).is_reserved(), "保留名称")
    path = local(root, windows.as_posix())
    # Python 3.11 Windows 上没有 is_junction，逐段排除重解析点。
    here = root
    for part in windows.parts:
        here /= part
        require(not (getattr(here.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "拒绝重解析点")
    require(path.is_file(), "限普通文件")
    return path


class _Scan:
    def __init__(self):
        self.items = {}
        self.gaps = set()
        self.count = Counter()
        self.refs = defaultdict(set)
        self.nrefs = 0

    def gap(self, reason):
        self.gaps.add(self.path + " " + reason)

    def add(self, kind, name, line, owner=None):
        require(len(self.items) < 4096 and len(name) <= 256, "候选过多或过长，请拆分")
        key = (self.path, kind, name)
        self.count[key] += 1
        ident = "I-" + digest([*key, self.count[key]])[:20]
        self.items[ident] = dict(path=self.path, line=line, kind=kind, name=name,
                                 callers=[owner] if owner else [])
        return ident

    def refer(self, name, owner):
        if owner:
            self.nrefs += 1
            require(self.nrefs <= 32768 and len(name) <= 256, "引用过多或过长，请拆分")
            self.refs[name].add(owner)

    def call(self, name, line, owner):
        if name in WRITES:
            self.add("write", name+"()", line, owner)
        self.refer(name, owner)

    def finish(self):
        total = 0
        for ident, row in self.items.items():
            if row["kind"] == "function":
                callers = self.refs[row["name"]] - {ident}
                total += len(callers)
                require(total <= 32768, "同名引用过多，须拆分")
                row["callers"] = sorted(callers)


class _Python(ast.NodeVisitor):
    def __init__(self, scan):
        self.s = scan
        self.owner = None

    def visit_FunctionDef(self, node):
        previous = self.owner
        self.owner = self.s.add("function", node.name, node.lineno)
        self.generic_visit(node)
        self.owner = previous

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        name = getattr(node.func, "attr", getattr(node.func, "id", None))
        if not name or name in ("eval", "getattr", "exec"):
            self.s.gap("动态调用需追踪")
        elif name in EVENTS:
            key = self.s.add("dispatch", name, node.lineno, self.owner)
            for arg in node.args:
                if isinstance(arg, ast.Name):
                    self.s.refer(arg.id, key)
        else:
            self.s.call(name, node.lineno, self.owner)
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.ctx, ast.Store):
            self.s.add("write", "." + node.attr, node.lineno, self.owner)
        self.generic_visit(node)


def _events(scan, text, line, owner):
    for match in ACTION.finditer(text):
        scan.add("dispatch", match[1], line, owner)
    for match in ASSIGN.finditer(text):
        scan.add("write", "."+(match[1] or match[2]), line, owner)
    for match in CALL.finditer(text):
        if match[1] not in EVENTS:
            scan.call(match[1], line, owner)
            continue
        args = text[match.end():match.end()+300]
        event = re.match(r"""\s*['"]([^'"]{1,80})['"]\s*,\s*([\w$]+)?""", args)
        key = scan.add("dispatch", event[1] if event else match[1], line, owner)
        if event and event[2]:
            scan.refer(event[2], key)
        else:
            scan.gap("动态分发或内联回调需人工核对")


def _frontend(scan, lines):
    owner = None
    depth = 0
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith(("//", "/*", "*", "<!--")):
            continue
        start = 0
        method = METHOD.match(line)
        if method:
            owner = scan.add("function", method[1], i)
            start = method.end()
        for m in DECL.finditer(line, start):
            _events(scan, line[start:m.start()], i, owner)
            owner = scan.add("function", m[1], i)
            start = m.end()
        _events(scan, line[start:], i, owner)
        depth += line.count("{") - line.count("}")
        if depth <= 0:
            owner = None
    if depth:
        scan.gap("括号计数不平衡，需复核跨行结构")


def _extract(scan, suffix, text):
    lines = text.splitlines()
    require(all(len(line) <= 16384 for line in lines), "单行过长，请使用未压缩源文件")
    if suffix == ".py":
        _Python(scan).visit(ast.parse(text))
    elif suffix in FRONT:
        _frontend(scan, lines)
    elif suffix in (".md", ".txt", ".mdx", ".rst"):
        for i, line in enumerate(lines, 1):
            for m in DOC.finditer(line):
                scan.add("requirement", m[0], i)
    else:
        scan.gap("格式未支持")


def _read(scan, name, path, left):
    scan.path = name
    with path.open("rb") as stream:
        raw = stream.read(min(left, LIMIT)+1)
    require(len(raw) <= min(left, LIMIT), "单文件限 2 MiB，总量限 8 MiB，请拆分")
    before = len(scan.items)
    try:
        _extract(scan, path.suffix.lower(), raw.decode("utf-8-sig"))
    except (SyntaxError, UnicodeError, RecursionError, OverflowError):
        scan.gap("编码或语法无法完整解析")
    if len(scan.items) == before:
        scan.gap("未提取到入口")
    return len(raw), hashlib.sha256(raw).hexdigest()


def _previous(values):
    require(isinstance(values, list) and len(values) <= 4096, "previous 须为入口 ID 数组")
    for v in values:
        require(isinstance(v, str) and 0 < len(v) <= 128 and v == v.strip() and "/" not in v, "无效入口 ID")
    require(len(set(values)) == len(values), "旧入口 ID 重复")
    return set(values)


def inventory(root, data, rules):
    require(isinstance(data, dict) and data.keys() <= {"paths","previous"}, "仅接受 paths 和 previous")
    previous = _previous(data.get("previous", []))
    scan, files, left = _Scan(), {}, LIMIT * 4
    for name, path in _paths(root.resolve(), data.get("paths"), rules):
        count, files[name] = _read(scan, name, path, left)
        left -= count
    scan.finish()
    ids = set(scan.items)
    removed = sorted(previous - ids)
    if removed:
        scan.gaps.add("旧入口减少，须逐项说明删除、改名或未提取原因")
    return dict(version=digest(files), files=files, entries=sorted(ids), evidence=scan.items,
                added=sorted(ids-previous), removed=removed, gaps=sorted(scan.gaps),
                limitation="仅显式文件中的静态候选，同名引用、动态分发和实际可达性须另核", executed=False)
