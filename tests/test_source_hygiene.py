"""源码卫生检查（tools/lint_source.py）的两件事：仓库现在是干净的；检查器对每类残留都抓得到、对合法写法不误报。"""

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
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                findings = scan_snippet(source)
                self.assertEqual(len(findings), 1, findings)
                self.assertTrue(findings[0].startswith(expected), findings)

    def test_explicit_comparisons_on_element_are_fine(self):
        for source in ("if skill.element is not None:\n    pass\n", "if skill.element == ElementType.NORMAL:\n    pass\n",
                       "if skill.element is None or flag:\n    pass\n"):
            self.assertEqual(scan_snippet(source), [], source)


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

    def test_aggregate_reexport_module_is_skipped(self):
        findings = scan_snippet("from .enums import Phase, Terrain\n", "nexus/core/model.py")
        self.assertEqual(findings, [])
