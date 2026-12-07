"""源码卫生检查（零依赖）：未使用的导入，以及本项目真实出过问题的几类残留。

用法：
    python tools/lint_source.py            # 扫描 nexus/ tests/ tools/ run.py；有问题时退出码为 1

这不是通用 linter。它只检查这个工程里反复出现过的低级错误：
- 未使用的导入。类型注释（`# type: ...`）与带 `# noqa` 的再导出算作使用；
  `nexus/core/model.py` 是有意的汇总再导出模块，跳过
- 字面量残留（只看代码，不看字符串内容）：`if False`、行内 `__import__`、函数体只有 `...`
- 注释里的 `TODO` / `FIXME`：没做完的标记不该留在仓库里
- `__all__`：本工程不做星号导入，它只出现在误生成的文件尾部
- 对 `.element`、`.route`、`.winner` 这类字段使用真值判断：它们是 IntEnum 成员或整数，第一个成员 /
  0 号是有效取值却是假值（`VictoryRoute.ACE == 0`：王牌路线获胜时投影里 `route` 会变成 None）
- 文件中间的导入：`nexus/` 下的模块必须在文件顶部导入；脚本为了先改 `sys.path` 而后置的导入要写 `# noqa`

设计动机：长文件是在一次输出里写完的，出错位置高度集中在文件末尾；
编译能过的残留（多余的 `__all__`、没用的导入）只能靠这种检查发现。
"""

import ast
import io
import os
import re
import sys
import tokenize
from contextlib import closing

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN = ("nexus", "tests", "tools", "run.py")

#: 有意的汇总再导出模块：导入即用途
REEXPORT_MODULES = {"nexus/core/model.py"}
#: 入口脚本：先把自己加进 sys.path 再导入，后置导入是必然的
ENTRY_SCRIPTS = {"nexus/__main__.py"}

TYPE_COMMENT = re.compile(r"#\s*type:\s*(.+)$")
IDENTIFIER = re.compile(r"[A-Za-z_]\w*")

JUNK = (
    (re.compile(r"\bif False\b"), "`if False` 残留"),
    (re.compile(r"__import__\("), "行内 __import__"),
    (re.compile(r"^\s*\.\.\.\s*$"), "函数体只有 `...`"),
    (re.compile(r"^__all__ = "), "文件尾部 __all__"),
)

#: 注释里的未完成标记。规格书不允许把没做完的东西当成做完了，注释里留下标记就是没做完
COMMENT_MARKERS = ((re.compile(r"\bTODO\b|\bFIXME\b"), "TODO / FIXME"),)


def python_files(root):
    for entry in SCAN:
        path = os.path.join(root, entry)
        if os.path.isfile(path):
            yield path
            continue
        for folder, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in sorted(files):
                if name.endswith(".py"):
                    yield os.path.join(folder, name)


def logical_line_end(lines, first):
    """从 1 起的第 first 行开始的逻辑行结束于第几行。"""
    depth = 0
    for index in range(first - 1, len(lines)):
        code = lines[index].split("#")[0]
        depth += code.count("(") - code.count(")")
        if depth <= 0 and code.strip():
            return index + 1
    return len(lines)


#: 取值是 IntEnum 成员、或者 0 也是有效值的整数：对它们做真值判断会把第一个成员 / 0 号当成"没有"
#: （`VictoryRoute.ACE == 0`、`ElementType.NORMAL == 0`、`ActionKind.DRAFT_PICK == 0`、蓝方是 0 号……）
ZERO_IS_A_VALUE = ("element", "route", "outcome", "life", "shape", "role", "movement", "terrain", "weather", "field",
                   "phase", "projectile", "kind", "status", "owner", "winner", "viewer", "player", "actor",
                   "active_player", "priority_player", "actor_player", "unit_id", "decider")


def truthiness_findings(tree, relative=""):
    """出现在真值位置上的 `.route`、`.element`、`.winner`……：条件、`and` / `or` 的前几项、`not` 的操作数。"""
    findings = []
    path = relative.replace(os.sep, "/")
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.While, ast.IfExp)):
            tests = [node.test]
        elif isinstance(node, ast.BoolOp):
            tests = node.values[:-1]                 # 最后一项是结果，不在真值位置上
        elif isinstance(node, ast.comprehension):
            tests = node.ifs
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            tests = [node.operand]
        else:
            continue
        for test in tests:
            if not isinstance(test, ast.Attribute) or test.attr not in ZERO_IS_A_VALUE:
                continue
            if _holds_a_string(test) or path.startswith(LAYER_EXCEPTIONS.get(test.attr, ())):
                continue
            findings.append((test.lineno, test.attr))
    return findings


#: 同名但在这些接收者上是字符串（不是枚举）：`GameAction.route` 是宣言路线 / 进化目标 / 链接 ID 的字符串
STRING_HOLDERS = {"route": ("action",)}
#: 这一层里这个属性不是枚举：界面的 `TileModel.field` 是场地在投影里的条目（字典）
LAYER_EXCEPTIONS = {"field": ("nexus/presentation",)}


def _holds_a_string(attribute):
    receiver = attribute.value
    leaf = receiver.id if isinstance(receiver, ast.Name) else (
        receiver.attr if isinstance(receiver, ast.Attribute) else "")
    return leaf in STRING_HOLDERS.get(attribute.attr, ())


def string_literal(node):
    """``node`` 是字符串字面量时给出它的文字，否则给出 ``None``。3.8 起解析成 ``ast.Constant``；3.7 是
    ``ast.Str``（3.8 起弃用，在 3.12 上按名字取它是弃用警告，所以这里只认类名）。"""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if type(node).__name__ == "Str":
        return node.s
    return None


def used_names(source):
    """源码里被引用过的名字：普通引用、属性链的根、类型注释里的名字。"""
    used = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            base = node
            while isinstance(base, ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name):
                used.add(base.id)
    for line in source.splitlines():
        match = TYPE_COMMENT.search(line)
        if match:
            used.update(IDENTIFIER.findall(match.group(1)))
    return used


def masked_lines(source, mask_comments):
    """逐行返回文本：字符串（以及可选的注释）的内容替换成空格，行号不变。"""
    masked = [list(line) for line in source.splitlines()]
    hidden = (tokenize.STRING, tokenize.COMMENT) if mask_comments else (tokenize.STRING,)
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type not in hidden:
            continue
        for lineno in range(token.start[0], token.end[0] + 1):
            row = masked[lineno - 1]
            start = token.start[1] if lineno == token.start[0] else 0
            end = token.end[1] if lineno == token.end[0] else len(row)
            for column in range(start, min(end, len(row))):
                row[column] = " "
    return ["".join(row) for row in masked]


def scan_file(path, relative):
    with closing(io.open(path, encoding="utf-8")) as stream:
        source = stream.read()
    lines = source.splitlines()
    findings = []
    for lineno, line in enumerate(masked_lines(source, mask_comments=True), 1):
        for pattern, why in JUNK:
            if pattern.search(line):                   # 只看代码：字符串与注释里提到这些词不算
                findings.append("%s:%d  %s" % (relative, lineno, why))
    for lineno, line in enumerate(masked_lines(source, mask_comments=False), 1):
        for pattern, why in COMMENT_MARKERS:
            if pattern.search(line):
                findings.append("%s:%d  %s" % (relative, lineno, why))
    tree = ast.parse(source)
    for lineno, attribute in truthiness_findings(tree, relative):
        findings.append("%s:%d  对 .%s 用真值判断（0 也是它的有效取值；要比较就写 `is not None` 或 `== …`）" % (
            relative, lineno, attribute))
    findings.sort(key=lambda text: int(text.split(":", 1)[1].split()[0]))   # 按行号输出
    if relative.replace(os.sep, "/") in REEXPORT_MODULES:
        return findings
    used = used_names(source)
    seen_code = False
    path = relative.replace(os.sep, "/")
    strict = path.startswith("nexus/") and path not in ENTRY_SCRIPTS
    body = tree.body
    docstring = body[0] if body and isinstance(body[0], ast.Expr) and string_literal(body[0].value) is not None \
        else None
    for node in body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            seen_code = seen_code or node is not docstring
            continue
        end = logical_line_end(lines, node.lineno)
        noted = any("# noqa" in text for text in lines[node.lineno - 1:end])
        if seen_code and not (noted and not strict):
            findings.append("%s:%d  文件中间的导入（应放在文件顶部）" % (relative, node.lineno))
        if noted:
            continue                                   # 有意的再导出
        for alias in node.names:
            bound = alias.asname or alias.name.split(".")[0]
            if bound != "*" and bound not in used:
                findings.append("%s:%d  未使用的导入 %s" % (relative, node.lineno, bound))
    return findings


def scan_root(root):
    findings = []
    for path in python_files(root):
        findings.extend(scan_file(path, os.path.relpath(path, root)))
    return findings


def main():
    findings = scan_root(ROOT)
    for text in findings:
        print(text)
    print("源码卫生检查：%s" % ("通过" if not findings else "%d 处问题" % len(findings)))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
