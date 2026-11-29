"""程序的界面入口：QApplication、字体回退、全局样式表、主窗口。``run.py`` 调用 ``run_gui()``。

测试与截图工具先调用 ``ensure_app()`` 再建任何控件：一个进程里只建一个 QApplication。
"""

import sys
from typing import Optional

from PyQt5.QtGui import QFont, QIcon
from PyQt5.QtWidgets import QApplication

from ..ai.rule_agent import RuleAgent
from ..core.data.registry import DataRegistry
from . import theme
from .main_window import MainWindow
from .settings import Settings

_APP = None  # type: Optional[QApplication]
_STYLED = None  # type: Optional[int]                 # 已经登记过字体 / 调色板 / 样式表的那个 QApplication 的 id


def ensure_app() -> QApplication:
    """进程里唯一的一个 QApplication（测试若已自己建了一个就用那个）。
    登记字体回退、深色调色板与全局样式表；对同一个应用只登记一次。"""
    global _APP, _STYLED
    app = QApplication.instance()
    if app is None:
        if _APP is None:
            _APP = QApplication(["pokenexus"])     # 不把命令行参数交给 Qt：它们是给解释器 / 测试的
        app = _APP
    if _STYLED != id(app):
        QFont.insertSubstitution(theme.FONT_FAMILY, theme.FONT_FALLBACK)
        app.setPalette(theme.palette())
        app.setStyleSheet(theme.stylesheet())
        _STYLED = id(app)
    return app


def run_gui() -> int:
    """启动图形界面，返回退出码。Qt 起不来（没有显示器、缺平台插件）时说明原因并返回 1。"""
    try:
        app = ensure_app()
    except Exception as exc:
        sys.stderr.write("无法启动图形界面：%s\n" % exc)
        return 1
    registry = DataRegistry.load()
    window = MainWindow(registry, Settings.load(), agent_factory=RuleAgent)
    icon = window.assets.app_icon()
    if icon is not None:
        app.setWindowIcon(QIcon(icon))
    window.fit_to_screen()
    window.show()
    return app.exec_()
