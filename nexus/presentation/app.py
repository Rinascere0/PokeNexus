"""程序的界面入口：QApplication、字体回退、全局样式表、主窗口。``run.py`` 调用 ``run_gui()``。

这是独立运行时的入口：它给整个应用设样子、建自己的主窗口。嵌在别的程序里运行时不经这里，
宿主建一个 ``embedded=True`` 的 ``MainWindow``（见 ``main_window.py``）。

测试与截图工具先调用 ``ensure_app()`` 再建任何控件：一个进程里只建一个 QApplication。
"""

import sys
from typing import Optional

from PyQt5.QtGui import QFont, QIcon
from PyQt5.QtWidgets import QApplication

from ..ai.rule_agent import RuleAgent
from ..core.data.registry import DataRegistry
from . import theme
from .assets import AssetStore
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


def run_gui(assets=None) -> int:
    """启动图形界面，返回退出码。Qt 起不来（没有显示器、缺平台插件）时说明原因并返回 1。
    ``assets``：素材仓的目录（``run.py --assets``）；不给就自动查找（``assets.find_assets``）。"""
    try:
        app = ensure_app()
    except Exception as exc:
        sys.stderr.write("无法启动图形界面：%s\n" % exc)
        return 1
    store = AssetStore(shared=assets)
    if store.shared is None:
        sys.stderr.write("没有找到素材仓（PBE_assets）：棋子和图标没有图。\n"
                         "git submodule update --init resource/assets，或者用 PBE_ASSETS / --assets 指定它的目录。\n")
    registry = DataRegistry.load()
    window = MainWindow(registry, Settings.load(), agent_factory=RuleAgent, assets=store)
    icon = window.assets.app_icon()
    if icon is not None:
        app.setWindowIcon(QIcon(icon))
    window.fit_to_screen()
    window.show()
    return app.exec_()
