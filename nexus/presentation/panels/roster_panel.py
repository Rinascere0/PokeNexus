"""己方伙伴面板（设计 06 §2 的左栏）：六只伙伴的名单与状态，点击一行 = 在棋盘上选中它；
底部是双方的胜利进度（``VictoryPanel`` 从右栏移到这里——《UI 优化方案》§4.1 的三列布局）。

只显示己方合法信息：位置、休眠、击倒都是本人该知道的；击倒的伙伴留在槽位里灰化标记 KO。
窄窗口（或展开情报手册棋盘放不下时）整个面板收起：棋盘面积优先于次要面板。
"""

from typing import Any, Dict, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from .. import theme
from ..assets import AssetStore
from ..view_model import LIFE_NAMES, tile_name
from . import label
from .victory_panel import VictoryPanel

ICON = 32


class RosterRow(QFrame):
    """名单里的一行：图标、名字、状态与位置。击倒的灰化，仍留在槽位。"""

    clicked = pyqtSignal(int)

    def __init__(self, index: int, parent=None) -> None:
        super().__init__(parent)
        self.index = index
        self.unit_id = None  # type: Optional[int]
        self.clickable = False
        self.setObjectName("roster_row_%d" % index)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(ICON, ICON)
        self.icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.icon)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.title = label("", name="roster_name_%d" % index)
        self.detail = label("", name="roster_state_%d" % index, small=True, muted=True)
        text.addWidget(self.title)
        text.addWidget(self.detail)
        layout.addLayout(text, 1)
        self.setCursor(Qt.ArrowCursor)
        self.clear()

    def clear(self) -> None:
        """交接前：名字与图标都是上一位玩家的东西，全部抹掉。"""
        self.unit_id = None
        self.clickable = False
        self.icon.setPixmap(QPixmap())
        self.title.setText("")
        self.detail.setText("")
        self.setCursor(Qt.ArrowCursor)
        self._style(False)

    def set_unit(self, unit: Dict[str, Any], assets: AssetStore, selected: bool) -> None:
        self.unit_id = int(unit["id"])
        icon = assets.icon(unit["species_id"], ICON)
        self.icon.setPixmap(icon if icon is not None else QPixmap())
        life = str(unit["life"])
        state = LIFE_NAMES.get(life, life)
        place = tile_name(int(unit["position"])) if unit.get("position") is not None else "未部署"
        self.title.setText("<b>%s</b>" % unit["name"])
        self.detail.setText("%s · %s · HP %d/%d" % (state, place, int(unit["hp"]), int(unit["max_hp"])))
        self.clickable = life != "DEFEATED" and unit.get("position") is not None
        self.setCursor(Qt.PointingHandCursor if self.clickable else Qt.ArrowCursor)
        self._style(selected)

    def _style(self, selected: bool) -> None:
        if selected:
            self.setStyleSheet("#roster_row_%d { border: 1px solid %s; border-radius: 8px; background: %s; }"
                               % (self.index, theme.ACCENT, theme.RAISED))
        elif self.unit_id is not None and not self.clickable:
            self.setStyleSheet("#roster_row_%d { border: 1px solid transparent; border-radius: 8px; }"
                               " #roster_row_%d QLabel { color: #6c7a93; }" % (self.index, self.index))
        else:
            self.setStyleSheet("#roster_row_%d { border: 1px solid transparent; border-radius: 8px; }"
                               " #roster_row_%d:hover { border-color: %s; }"
                               % (self.index, self.index, theme.BORDER))

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self.clickable and self.unit_id is not None and event.button() == Qt.LeftButton \
                and self.rect().contains(event.pos()):
            self.clicked.emit(self.unit_id)


class RosterPanel(QFrame):
    """左栏：名单 + 胜利进度。宽度固定，放不下时由对局屏整体收起。"""

    unitSelected = pyqtSignal(int)          # 点了一行：选中这只伙伴（等同在棋盘上点它）

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.assets = assets
        self.setObjectName("roster_panel")
        self.setProperty("panel", True)
        self.setFixedWidth(224)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(4)
        self.heading = label("", name="roster_heading")
        self.heading.setProperty("heading", True)
        outer.addWidget(self.heading)
        self.rows = [RosterRow(index) for index in range(6)]
        for row in self.rows:
            row.clicked.connect(self.unitSelected.emit)
            outer.addWidget(row)
        outer.addStretch(1)
        self.victory = VictoryPanel()
        outer.addWidget(self.victory)
        self.selected = None  # type: Optional[int]
        self.view = None  # type: Optional[Dict[str, Any]]
        self.clear()

    def clear(self) -> None:
        """交接前：名单与胜利进度都是上一位玩家的东西。"""
        self.heading.setText("")
        self.selected = None
        self.view = None
        for row in self.rows:
            row.clear()
        self.victory.clear()

    def set_view(self, view: Dict[str, Any]) -> None:
        self.view = view
        units = list(view["own_units"])[:6]
        active = sum(1 for unit in units if unit["life"] == "ACTIVE")
        self.heading.setText("己方伙伴 %d/6 激活" % active)
        for index, row in enumerate(self.rows):
            if index < len(units):
                row.set_unit(units[index], self.assets, selected=int(units[index]["id"]) == self.selected)
            else:
                row.clear()
        self.victory.set_view(view)

    def set_selected(self, unit_id: Optional[int]) -> None:
        """棋盘上点了单位（或取消）：名单的高亮跟着走。"""
        self.selected = unit_id
        if self.view is not None:
            self.set_view(self.view)
