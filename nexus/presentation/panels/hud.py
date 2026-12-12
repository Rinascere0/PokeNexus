"""顶栏（设计 06 §2）：轮次与先手 / 行动方、天气、双方的 AP、CP、强化个数与是否已建立链接。全部是公开信息。

AP 之外加一条分段条（《UI 优化方案》§4.1）：每轮的 AP 预算是规则集里的公开档位
（``ruleset.ap_of(轮次)``），条只是一眼能看出"这一轮还剩多少"，数字仍以文字为准。
"""

from typing import Any, Dict, List

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

from .. import theme
from ..view_model import public_powers, side_name
from . import label

WEATHER_NAMES = {"none": "无", "rain": "雨", "sun": "晴"}


class ApBar(QWidget):
    """一方的 AP 分段条：``value`` 是剩下的 AP，``maximum`` 是这一轮的预算（规则集公开档位）。"""

    def __init__(self, side: int, parent=None) -> None:
        super().__init__(parent)
        self.side = side
        self.setObjectName("hud_ap_%d" % side)
        self.setFixedSize(76, 14)
        self.value = 0
        self.maximum = 0

    def set_ap(self, value: int, maximum: int) -> None:
        self.value, self.maximum = max(0, int(value)), max(0, int(maximum))
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        cell = (self.width() - 4.0) / 6.0                       # 最多画 6 段：一轮的预算不会更多
        for index in range(min(max(self.maximum, self.value), 6)):
            rect = QRectF(index * (cell + 2.0), 1.5, cell, self.height() - 3.0)
            if index < self.value:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(theme.SIDE_COLOR[self.side]))
            else:
                painter.setPen(QPen(QColor(theme.BORDER), 1.0))
                painter.setBrush(QColor(theme.PANEL_ALT))
            painter.drawRoundedRect(rect, 2, 2)


class HudBar(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("hud")
        self.setProperty("panel", True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(10)
        self.turn = label("", name="hud_turn")
        self.weather = label("", name="hud_weather", muted=True)
        self.blue = label("", name="hud_blue")
        self.red = label("", name="hud_red")
        self.blue_bar = ApBar(0)
        self.red_bar = ApBar(1)
        self.status = label("", name="hud_status", muted=True, wrap=True)
        self.handbook = QPushButton("情报手册")
        self.handbook.setObjectName("hud_handbook")
        self.handbook.setCheckable(True)              # 按下 = 在对局屏右侧展开情报手册
        self.handbook.setToolTip("开 / 关情报手册：棋盘图例、你的情报概况、情报等级、胜利条件、行动经济")
        self.settings = QPushButton("⚙")
        self.settings.setObjectName("hud_settings")
        self.settings.setFixedWidth(34)
        self.settings.setToolTip("设置（动画、快速交接、坐标……）")
        for widget in (self.turn, self.weather, self.blue, self.blue_bar, self.red, self.red_bar):
            layout.addWidget(widget)
        layout.addWidget(self.status, 1)
        layout.addWidget(self.handbook)
        layout.addWidget(self.settings)
        self.clear()

    def clear(self) -> None:
        for widget in (self.turn, self.weather, self.blue, self.red, self.status):
            widget.setText("")
        self.blue_bar.set_ap(0, 0)
        self.red_bar.set_ap(0, 0)

    def _show(self, turn: str, world: Dict[str, Any], players: List[Dict[str, Any]], round_no: int) -> None:
        self.turn.setText(turn)
        remaining = " (%d)" % world["weather_remaining"] if world["weather"] != "none" else ""
        self.weather.setText("天气：%s%s" % (WEATHER_NAMES.get(world["weather"], world["weather"]), remaining))
        for widget, bar, player in zip((self.blue, self.red), (self.blue_bar, self.red_bar),
                                       sorted(players, key=lambda player: player["id"])):
            widget.setText("%s  AP %d · CP %d%s%s" % (
                side_name(player["id"]), player["ap"], player["cp"], public_powers(player),
                "（已结束）" if player["ended"] else ""))
            widget.setStyleSheet("color: %s; font-weight: bold;" % theme.SIDE_COLOR[player["id"]])
            bar.set_ap(player["ap"], self._budget(round_no))

    @staticmethod
    def _budget(round_no: int) -> int:
        """这一轮的 AP 预算：规则集里的公开档位（与手册同一来源）。"""
        from ..view_model import get_registry
        return int(get_registry().ruleset.ap_of(round_no))

    def set_view(self, view: Dict[str, Any]) -> None:
        """玩家视角：只用投影里的公开部分。"""
        meta = view["meta"]
        self._show("第 %d 轮 · 先手 %s · 行动 %s" % (
            meta["round"], side_name(meta["priority_player"]), side_name(meta["active_player"])),
            view["world"], [view["you"], view["opponent"]], int(meta["round"]))

    def set_spectator(self, spec: Dict[str, Any]) -> None:
        """全知视角（结算屏、全知回放）。"""
        meta = spec["meta"]
        self._show("第 %d 轮 · 先手 %s · 行动 %s" % (
            meta["round"], side_name(meta["priority_player"]), side_name(meta["active_player"])),
            spec["world"], spec["players"], int(meta["round"]))

    def set_status(self, text: str) -> None:
        self.status.setText(text)
