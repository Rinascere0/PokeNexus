"""任务 0.7：分层隔离守卫（AST 扫描）。

- nexus/core 不得引用 PyQt5、random、time；除 data/registry.py 外不得做文件读写
- nexus/ai 不得引用规则引擎与状态模型（只能看 PlayerView）
- nexus/presentation 不得 import nexus.core.engine.rules_engine / nexus.core.model
- nexus/ 的任何地方都不得绝对导入 Pokemon_Battle_Env 的顶层包：嵌在它里面运行时那些包就在 sys.path 上，
  用了它们，本仓库单独检出时就跑不了（方向只能反过来：是它 import 本工程）
"""

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEXUS = os.path.join(ROOT, "nexus")

#: Pokemon_Battle_Env 的顶层包和顶层目录
HOST_PACKAGES = ("ai", "data", "engine", "lib", "main", "team", "tests", "tools", "ui", "web")


def _python_files(subdir):
    base = os.path.join(NEXUS, subdir)
    if not os.path.isdir(base):
        return []
    out = []
    for dirpath, _dirs, files in os.walk(base):
        for name in files:
            if name.endswith(".py"):
                out.append(os.path.join(dirpath, name))
    return sorted(out)


def _modules(tree):
    """产出 (模块名, 节点)：import x.y 与 from x.y import z 都算。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node
        elif isinstance(node, ast.ImportFrom):
            if not node.level:                       # 相对导入永远在本工程之内
                yield (node.module or ""), node


def _parse(path):
    with open(path, "r", encoding="utf-8") as handle:
        return ast.parse(handle.read(), filename=path)


def _rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


class TestCoreIsolation(unittest.TestCase):
    def setUp(self):
        self.files = _python_files(os.path.join("core"))
        self.assertTrue(self.files, "nexus/core 下没有找到 Python 文件")

    def _assert_no_import(self, forbidden_prefixes, files):
        bad = []
        for path in files:
            for module, node in _modules(_parse(path)):
                for prefix in forbidden_prefixes:
                    if module == prefix or module.startswith(prefix + "."):
                        bad.append("%s:%d import %s" % (_rel(path), node.lineno, module))
        self.assertEqual(bad, [], "发现被禁止的 import：\n  " + "\n  ".join(bad))

    def test_core_does_not_import_qt(self):
        self._assert_no_import(["PyQt5", "PyQt6", "PySide", "PySide2", "PySide6"], self.files)

    def test_core_does_not_import_random_or_time(self):
        self._assert_no_import(["random", "time", "secrets", "uuid"], self.files)

    def test_core_does_not_import_upper_layers(self):
        self._assert_no_import(["nexus.app", "nexus.ai", "nexus.presentation"], self.files)

    def test_core_file_io_only_in_registry(self):
        io_calls = {"open", "read_text", "write_text", "read_bytes", "write_bytes"}
        bad = []
        for path in self.files:
            tree = _parse(path)
            allowed = _rel(path).endswith("core/data/registry.py")
            if allowed:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    name = func.id if isinstance(func, ast.Name) else (
                        func.attr if isinstance(func, ast.Attribute) else "")
                    if name in io_calls:
                        bad.append("%s:%d %s()" % (_rel(path), node.lineno, name))
        self.assertEqual(bad, [], "core 中只有 data/registry.py 可以读写文件：\n  " + "\n  ".join(bad))

    def test_core_has_no_print(self):
        bad = []
        for path in self.files:
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                    bad.append("%s:%d" % (_rel(path), node.lineno))
        self.assertEqual(bad, [], "core 不应直接 print：\n  " + "\n  ".join(bad))


class TestAiIsolation(unittest.TestCase):
    def test_ai_does_not_touch_truth(self):
        files = _python_files(os.path.join("ai"))
        if not files:
            self.skipTest("nexus/ai 尚未创建")
        bad = []
        for path in files:
            for module, node in _modules(_parse(path)):
                forbidden = (module == "random" or module.startswith("random.")
                             or module.startswith("nexus.core.model") or "rules_engine" in module)
                if forbidden:
                    bad.append("%s:%d import %s" % (_rel(path), node.lineno, module))
        self.assertEqual(bad, [], "AI 不得接触真值或系统随机：\n  " + "\n  ".join(bad))


class TestPresentationIsolation(unittest.TestCase):
    def test_presentation_does_not_import_truth(self):
        files = _python_files(os.path.join("presentation"))
        if not files:
            self.skipTest("nexus/presentation 尚未创建")
        bad = []
        for path in files:
            for module, node in _modules(_parse(path)):
                if module.startswith("nexus.core.model") or "rules_engine" in module:
                    bad.append("%s:%d import %s" % (_rel(path), node.lineno, module))
        self.assertEqual(bad, [], "界面不得 import 状态模型或引擎门面：\n  " + "\n  ".join(bad))


class TestTheHostIsNotImported(unittest.TestCase):
    def test_nexus_does_not_import_pokemon_battle_env(self):
        bad = []
        for path in _python_files(""):
            for module, node in _modules(_parse(path)):
                if module.split(".")[0] in HOST_PACKAGES:
                    bad.append("%s:%d import %s" % (_rel(path), node.lineno, module))
        self.assertEqual(bad, [], "nexus/ 不得依赖宿主 Pokemon_Battle_Env：\n  " + "\n  ".join(bad))


if __name__ == "__main__":
    unittest.main()
