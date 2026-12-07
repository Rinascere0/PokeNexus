"""源码卫生检查（tools/lint_source.py）的两件事：仓库现在是干净的；检查器对每类残留都抓得到、对合法写法不误报。"""

import ast
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    spec = importlib.util.spec_from_file_location("lint_source", os.path.join(ROOT, "tools", "lint_source.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


LINT = _load()


def scan_snippet(source, name="snippet.py"):
    """把一段源码写进临时文件再扫描，返回问题列表（每条去掉文件名前缀）。"""
    handle, path = tempfile.mkstemp(suffix=".py", prefix="pokenexus_lint_")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(source)
        return [text.split("  ", 1)[1] for text in LINT.scan_file(path, name)]
    finally:
        os.remove(path)


class TestRepositoryIsClean(unittest.TestCase):
    def test_no_unused_imports_or_leftovers(self):
        self.assertEqual(LINT.scan_root(ROOT), [])


class TestCheckerFindsLeftovers(unittest.TestCase):
    def test_unused_import(self):
        findings = scan_snippet("import os\nimport sys\n\nprint(sys.argv)\n")
        self.assertEqual(findings, ["未使用的导入 os"])

    def test_literal_leftovers(self):
        cases = {
            "if False:\n    pass\n": "`if False` 残留",
            "x = __import__('os')\n": "行内 __import__",
            "def later():\n    ...\n": "函数体只有 `...`",
            "value = 1  # TODO 修掉\n": "TODO / FIXME",
            "__all__ = ['a', 'b']\n": "文件尾部 __all__",
            "name = skill.element.name if skill.element else None\n": "对 .element 用真值判断",
            "if skill.element:\n    pass\n": "对 .element 用真值判断",
            "if not spec.element and flag:\n    pass\n": "对 .element 用真值判断",
            "route = result.route.name if result.route else None\n": "对 .route 用真值判断",
            "if result.winner:\n    pass\n": "对 .winner 用真值判断",
            "x = [t for t in tiles if content.field]\n": "对 .field 用真值判断",
            "import sys\nNAME = 1\nimport os\nprint(os.sep, sys.argv)\n": "文件中间的导入",
            "import sys\ntry:\n    pass\nfinally:\n    pass\nimport os\nprint(os.sep, sys.argv)\n": "文件中间的导入",
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                findings = scan_snippet(source)
                self.assertEqual(len(findings), 1, findings)
                self.assertTrue(findings[0].startswith(expected), findings)

    def test_explicit_comparisons_on_element_are_fine(self):
        for source in ("if skill.element is not None:\n    pass\n", "if skill.element == ElementType.NORMAL:\n    pass\n",
                       "if skill.element is None or flag:\n    pass\n", "value = flag or result.route\n"):
            self.assertEqual(scan_snippet(source), [], source)

    def test_string_routes_and_view_fields_are_not_enums(self):
        """`GameAction.route` 是字符串；界面层里 `TileModel.field` 是字典：对它们做真值判断没有问题。
        同一个 `.field` 换到引擎里就是 `FieldKind`，照样要报。"""
        for name, source in (("nexus/core/actions.py", 'key = (action.route or "", other.action.route or "")\n'),
                             ("nexus/presentation/board.py", "return [t for t in model.tiles if t.field]\n")):
            self.assertEqual(scan_snippet(source, name), [], source)
        findings = scan_snippet("return [t for t in state.tiles if t.field]\n", "nexus/core/engine/x.py")
        self.assertEqual(findings[:1], ["对 .field 用真值判断（0 也是它的有效取值；要比较就写 `is not None` 或 `== …`）"])


class TestCheckerAcceptsLegitimateCode(unittest.TestCase):
    def test_names_used_only_in_type_comments_count_as_used(self):
        source = ("from typing import Any, Dict, List\n"
                  "\n"
                  "def f(items):\n"
                  "    # type: (List[int]) -> Dict[str, Any]\n"
                  "    return dict((i, i) for i in items)\n")
        self.assertEqual(scan_snippet(source), [])

    def test_noqa_reexports_are_kept_single_and_multi_line(self):
        single = "from .codec import clone  # noqa: F401 转出口\n"
        multi = "from .enums import (  # noqa: F401\n    Phase,\n    Terrain,\n)\n"
        self.assertEqual(scan_snippet(single), [])
        self.assertEqual(scan_snippet(multi), [])

    def test_strings_and_comments_are_not_code(self):
        source = ('''"""文档里可以提到 `if False`、TODO 和 __all__，这都不是代码。"""\n'''
                  "PATTERN = r'\\.element\\s+else\\b'\n"
                  "# 以前这里有 __import__('x')\n"
                  "HELP = '''\n"
                  "    ...\n"
                  "    if False:\n"
                  "'''\n")
        self.assertEqual(scan_snippet(source), [])

    def test_a_string_literal_is_known_on_every_python(self):
        """模块文档字符串靠它认：3.7 把字符串解析成 ``ast.Str``，3.8 起是 ``ast.Constant``（旧写法 ``ast.Str``
        在 3.12 上是弃用警告）。只认其中一种，在另一个版本上每个模块的文档字符串都会被当成"import 之前的
        代码"，检查器报出一千多处。"""
        def first(source):
            return ast.parse(source).body[0].value

        self.assertEqual([LINT.string_literal(first(source)) for source in ("'文字'", '"文字"', "b'bytes'", "1", "NAME")],
                         ["文字", "文字", None, None, None])
        self.assertEqual(scan_snippet('"""文档字符串\n有第二行"""\nimport os\nprint(os.sep)\n', "nexus/core/x.py"), [])

    def test_aggregate_reexport_module_is_skipped(self):
        findings = scan_snippet("from .enums import Phase, Terrain\n", "nexus/core/model.py")
        self.assertEqual(findings, [])

    def test_late_imports_are_fine_in_scripts_and_functions(self):
        """脚本先改 sys.path 再导入（带 noqa）、函数内部导入、模块文档字符串之后的导入：都不算问题；
        同样的后置导入在 nexus/ 下即使写了 noqa 也不行。"""
        for name, source in (
                ("tools/tool.py", "import sys\nsys.path.insert(0, '.')\nimport nexus  # noqa: E402\n"),
                ("nexus/core/x.py", "import os\n\n\ndef later():\n    import sys\n    return sys.argv, os.sep\n"),
                ("nexus/core/x.py", '"""文档字符串"""\nimport os\nimport sys\nprint(sys.argv, os.sep)\n'),
                ("nexus/core/x.py", "from . import a  # noqa: F401  (导入即注册)\nif a.READY:\n    a.run()\n")):
            with self.subTest(source=source):
                self.assertEqual(scan_snippet(source, name), [])
        strict = scan_snippet("import sys\nNAME = 1\nimport os  # noqa\nprint(os.sep, sys.argv)\n", "nexus/core/x.py")
        self.assertEqual(len(strict), 1, strict)
        self.assertTrue(strict[0].startswith("文件中间的导入"), strict)
