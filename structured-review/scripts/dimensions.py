"""从实现提取测试维度。只解析给定文本，不加载被测代码。"""
import ast
import re
from hashlib import sha256

from contract_checks import _value
from snapshot import require

_HINTS = {
    "转换": r"int|str|float|Decimal|parse\w*|Number|String|encode|decode|round|cast|normalize|convert",
    "环境": r"locale|settings|context|getcontext|localcontext|Context|traps|prec|cwd|environ|getenv|platform|timezone|config|options|flags",
    "类型": r"type|isinstance|issubclass|typeof|instanceof|class|prototype|constructor",
    "状态": r"set|add|remove|delete|update|append|clear|push|pop|write|cache|reset|save|commit|yield|global",
    "文本": r"strip|trim|replace|split|join|match|search|fullmatch|exec|test|lower|upper|slice|startswith|endswith",
    "集合": r"len|length|size|count|keys|items|get|has|indexOf|includes|sort|sorted|filter|map|reduce",
    "异常": r"except|raise|throw|catch|finally|reject|assert",
}
_ADVICE = {
    "转换": "同值换表示，超长、尾零、精度极限，异常语法在新旧解析器的接受范围",
    "环境": "同输入切换默认与非默认设置、上下文精度或异常策略，恢复后重入",
    "类型": "基类、子类、代理或不同运行环境的等价对象，覆盖隐式转换",
    "状态": "同一对象重试、共享引用、失败后状态与副作用次数",
    "文本": "完整词与子串、前后空白、转义、多字符分隔、大小写及非 ASCII",
    "集合": "缺失、空、零、重复、首末、不同顺序及保留旧值",
    "异常": "拒绝前后可见状态、异常类型、清理及下一次成功",
}


def fingerprint(data):
    return sha256(data.encode("utf8")).hexdigest()


def _python(source):
    tree = ast.parse(source)
    names, guards, constants = {}, {}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            names.setdefault(node.arg, node.lineno)
        if isinstance(node, (ast.If, ast.IfExp, ast.While, ast.Assert, ast.comprehension)):
            tests = node.ifs if isinstance(node, ast.comprehension) else [node.test]
            for test in tests:
                _guard(guards, constants, test)
        elif isinstance(node, (ast.BoolOp, ast.Compare)):
            _guard(guards, constants, node)
    return names, guards, constants


def _guard(guards, constants, test):
    names = set()
    for term in ast.walk(test):
        if isinstance(term, ast.Name):
            names.add(term.id)
        elif isinstance(term, ast.Attribute):
            names.add(term.attr)
        elif isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.USub):
            operand = getattr(term.operand, "value", None)
            if type(operand) is int:
                constants.add(-operand)
        elif isinstance(term, ast.Constant) and type(term.value) is int:
            constants.add(term.value)
    guards.setdefault(test.lineno, set()).update(names)


def _lexical(source):
    names, guards, constants = {}, {}, set()
    for line, s in enumerate(source.splitlines(), 1):
        params = re.search(r"(?:function\s*[\w$]*|def\s+\w+)\s*\(([^)]*)\)|\(([^)]*)\)\s*=>", s)
        if params:
            for part in (params[1] or params[2] or "").split(","):
                if part.strip().isidentifier():
                    names.setdefault(part.strip(), line)
        if re.search(r"\b(if|case|while|unless)\b|\?|&&|\|\||[=!<>]=", s):
            guards[line] = set(re.findall(r"[a-zA-Z_$]\w*", s))
            constants.update(map(int, re.findall(r"(?<![\w.])-?\d{1,12}\b", s)))
    return names, guards, constants


def _families(source):
    lines = source.splitlines()
    result = {}
    for kind, pattern in _HINTS.items():
        rule = re.compile(r"\b(?:" + pattern + r")\b", re.I)
        hits = [i for i, line in enumerate(lines, 1) if rule.search(line)]
        if hits:
            result[kind] = dict(lines=hits[:12], total=len(hits), probe=_ADVICE[kind])
    return result


def _flat(inputs):
    if not inputs:
        return []
    keys = set().union(*(c.keys() for c in inputs))
    return sorted(k for k in keys if len({_value([c[k]]) if k in c else "[]" for c in inputs}) == 1)


def dimensions(source, inputs=()):
    """输入为净化后的源码片段和已测试的字典。字段变化只作线索，不能证明分支触达。"""
    require(isinstance(source, str) and 0 < len(source) <= 500000, "提供相关实现文本")
    try:
        names, guards, numbers = _python(source)
        mode = "python-ast"
    except (SyntaxError, ValueError, RecursionError):
        names, guards, numbers = _lexical(source)
        mode = "lexical"
    inputs = list(inputs)
    keys = set().union(*(c.keys() for c in inputs))
    checks = {str(k):sorted(v) for k,v in sorted(guards.items())}
    return dict(version=fingerprint(source), mode=mode, params=names, guards=checks,
                missing=sorted(names.keys()-keys), fixed=_flat(inputs), families=_families(source),
                boundaries=sorted(n for n in numbers if abs(n) < 10**12))
