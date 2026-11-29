"""顶栏（设计 06 §2）：轮次与先手 / 行动方、天气、双方的 AP、CP、强化个数与是否已建立链接。全部是公开信息。"""

from typing import Any, Dict, List

from PyQt5.QtWidgets import QFrame, QHBoxLayout, QPushButton

from .. import theme
from ..view_model import public_powers, side_name
from . import label

WEATHER_NAMES = {"none": "无", "rain": "雨", "sun": "晴"}


class HudBar(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("hud")
        self.setProperty("panel", True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(14)
        self.turn = label("", name="hud_turn")
        self.weather = label("", name="hud_weather", muted=True)
        self.blue = label("", name="hud_blue")
        self.red = label("", name="hud_red")
        self.status = label("", name="hud_status", muted=True, wrap=True)
        self.handbook = QPushButton("情报手册")
        self.handbook.setObjectName("hud_handbook")
        self.handbook.setCheckable(True)              # 按下 = 在对局屏右侧展开情报手册
        self.handbook.setToolTip("开 / 关情报手册：棋盘图例、你的情报概况、情报等级、胜利条件、行动经济")
        self.settings = QPushButton("⚙")
        self.settings.setObjectName("hud_settings")
        self.settings.setFixedWidth(34)
        self.settings.setToolTip("设置（动画、快速交接、坐标……）")
        for widget in (self.turn, self.weather, self.blue, self.red):
            layout.addWidget(widget)
        layout.addWidget(self.status, 1)
        layout.addWidget(self.handbook)
        layout.addWidget(self.settings)
        self.clear()

    def clear(self) -> None:
        for widget in (self.turn, self.weather, self.blue, self.red, self.status):
            widget.setText("")

    def _show(self, turn: str, world: Dict[str, Any], players: List[Dict[str, Any]]) -> None:
        self.turn.setText(turn)
        remaining = " (%d)" % world["weather_remaining"] if world["weather"] != "none" else ""
        self.weather.setText("天气：%s%s" % (WEATHER_NAMES.get(world["weather"], world["weather"]), remaining))
        for widget, player in zip((self.blue, self.red), sorted(players, key=lambda player: player["id"])):
            widget.setText("%s  AP %d · CP %d%s%s" % (
                side_name(player["id"]), player["ap"], player["cp"], public_powers(player),
                "（已结束）" if player["ended"] else ""))
            widget.setStyleSheet("color: %s; font-weight: bold;" % theme.SIDE_COLOR[player["id"]])

    def set_view(self, view: Dict[str, Any]) -> None:
        """玩家视角：只用投影里的公开部分。"""
        meta = view["meta"]
        self._show("第 %d 轮 · 先手 %s · 行动 %s" % (
            meta["round"], side_name(meta["priority_player"]), side_name(meta["active_player"])),
            view["world"], [view["you"], view["opponent"]])

    def set_spectator(self, spec: Dict[str, Any]) -> None:
        """全知视角（结算屏、全知回放）。"""
        meta = spec["meta"]
        self._show("第 %d 轮 · 先手 %s · 行动 %s" % (
            meta["round"], side_name(meta["priority_player"]), side_name(meta["active_player"])),
            spec["world"], spec["players"])

    def set_status(self, text: str) -> None:
        self.status.setText(text)
