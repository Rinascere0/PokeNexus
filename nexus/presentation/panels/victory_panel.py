"""胜利进度（设计 06 §2）：双方的宣言、控制的遗迹数、击倒数、RP。

- 遗迹数、击倒数：公开信息，谁看都一样
- RP：己方是精确值；对方只有一个公开的下界 ``rp_floor``
"""

from typing import Any, Dict

from PyQt5.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from .. import theme
from ..view_model import ROUTE_NAMES, side_name
from . import label


class SideProgress(QFrame):
    def __init__(self, side: int, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("progress_%d" % side)
        self.side = side
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(10)
        self.title = label("", name="progress_title_%d" % side)
        self.facts = label("", name="progress_facts_%d" % side)
        layout.addWidget(self.title, 1)
        layout.addWidget(self.facts)

    def clear(self) -> None:
        self.title.setText("")
        self.facts.setText("")

    def set_side(self, name: str, declaration: Dict[str, Any], relics: int, defeated: int, rp: str) -> None:
        if declaration:
            self.title.setText("<b style='color:%s'>%s</b> 宣言「%s」· 第 %d 轮" % (
                theme.SIDE_COLOR[self.side], name, ROUTE_NAMES.get(declaration["route"], "—"),
                declaration["declared_round"]))
        else:
            self.title.setText("<b style='color:%s'>%s</b> 宣言：—" % (theme.SIDE_COLOR[self.side], name))
        self.facts.setText("遗迹 %d · 击倒 %d · RP %s" % (relics, defeated, rp))


class VictoryPanel(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("victory_panel")
        self.setProperty("panel", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.sides = [SideProgress(0), SideProgress(1)]
        for widget in self.sides:
            layout.addWidget(widget)
        self.clear()

    def clear(self) -> None:
        for widget in self.sides:
            widget.clear()

    def set_view(self, view: Dict[str, Any]) -> None:
        me = int(view["meta"]["viewer"])
        relics = [0, 0]
        for info in view["tiles"]:
            if info["terrain"] == "relic" and info["claim_owner"] in (0, 1):
                relics[info["claim_owner"]] += 1
        own_rp = sum(int(u["rp"]) for u in view["own_units"] if u["life"] != "DEFEATED")
        opponent = view["opponent"]
        rp = {me: str(own_rp), 1 - me: "≥ %d" % opponent["rp_floor"]}
        for side in (0, 1):
            player = view["you"] if side == me else opponent
            if side == me:
                defeated = sum(1 for u in view["own_units"] if u["life"] == "DEFEATED")
            else:
                defeated = opponent["defeated"]
            self.sides[side].set_side(side_name(side), player["declaration"] or {}, relics[side], defeated, rp[side])
