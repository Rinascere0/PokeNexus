"""主菜单（设计 06 §4）：标题 + 背景图；新对局 / 继续 / 回放 / 设置 / 退出。"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import theme
from ..assets import AssetStore
from ..panels import label


class MainMenuScreen(QWidget):
    newGame = pyqtSignal()
    loadGame = pyqtSignal()
    replay = pyqtSignal()
    settings = pyqtSignal()
    quit = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("main_menu")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        stage = QFrame()
        stage.setObjectName("menu_stage")
        stage.setStyleSheet("#menu_stage { background: %s; }" % theme.BG)
        outer.addWidget(stage)
        row = QHBoxLayout(stage)
        row.setContentsMargins(60, 40, 60, 40)
        self.background = QLabel()
        self.background.setObjectName("menu_background")
        self.background.setAlignment(Qt.AlignCenter)
        self.background.setScaledContents(True)
        background = assets.background()
        if background is not None:
            self.background.setPixmap(background)
        row.addWidget(self.background, 1)
        menu = QVBoxLayout()
        menu.setSpacing(10)
        self.title = label("PokéNexus", name="menu_title")
        self.title.setProperty("title", True)
        self.subtitle = label("宝可梦超融合 · 遗迹战场", name="menu_subtitle", muted=True)
        menu.addWidget(self.title)
        menu.addWidget(self.subtitle)
        menu.addSpacing(20)
        signals = {"new": self.newGame, "load": self.loadGame, "replay": self.replay,
                   "settings": self.settings, "quit": self.quit}
        self.buttons = {}  # type: dict
        for key, text in (("new", "新对局"), ("load", "继续对局"), ("replay", "回放"), ("settings", "设置"),
                          ("quit", "退出")):
            button = QPushButton(text)
            button.setObjectName("menu_%s" % key)
            button.setProperty("primary", key == "new")
            button.setFixedWidth(220)
            button.clicked.connect(lambda _checked=False, signal=signals[key]: signal.emit())
            menu.addWidget(button)
            self.buttons[key] = button
        menu.addStretch(1)
        self.version = label("", name="menu_version", muted=True)
        menu.addWidget(self.version)
        row.addLayout(menu)

    def set_has_saves(self, has_saves: bool) -> None:
        self.buttons["load"].setEnabled(has_saves)
        self.buttons["load"].setToolTip("" if has_saves else "还没有存档")

    def set_leave_text(self, text: str) -> None:
        """最后一颗按钮上的字：独立运行时是"退出"，嵌在宿主的一页里时是"返回大厅"。"""
        self.buttons["quit"].setText(text)

    def set_version(self, text: str) -> None:
        self.version.setText(text)
