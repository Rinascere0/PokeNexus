"""单位面板（设计 06 §2）：选中的己方单位的身份、HP / EP / XP / RP、疲劳、护盾、异常与技能；
没有选中单位时显示悬停格的情报（地形、线索、最后已知敌人）。HP 画成一条带数值的血条（《UI 优化方案》§4.2），
不用字符拼出。"""

from typing import Any, Dict, List, Optional, Tuple

from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import theme
from ..assets import AssetStore
from ..view_model import LIFE_NAMES, ROLE_NAMES, STATUS_NAMES, side_name, tile_intel_text, type_text
from . import Scroller, label

SHAPE_NAMES = {"self": "自身", "melee": "近战", "line": "直线", "blast": "周围", "target": "指定", "area": "区域",
               "global": "全图"}


class HpBar(QFrame):
    """一条血条：底槽加分段填充，颜色随比例变化；旁边写数值。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("unit_hp_bar")
        self.setFixedHeight(14)
        self.ratio = 0.0
        self.label = label("", name="unit_hp_text", small=True)
        self.label.setMinimumWidth(64)
        self.label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 4, 2)
        row.setSpacing(6)
        self.track = HpTrack(self)
        row.addWidget(self.track, 1)
        row.addWidget(self.label)
        self.set_hp(0, 0)

    def set_hp(self, hp: int, max_hp: int) -> None:
        self.ratio = max(0.0, min(1.0, hp / float(max_hp or 1)))
        self.label.setText("HP %d/%d" % (hp, max_hp) if max_hp else "")
        self.track.update()

    def color(self) -> QColor:
        if self.ratio > 0.6:
            return QColor(theme.GREEN)
        return QColor("#f4d03f") if self.ratio > 0.3 else QColor(theme.CORAL)


class HpTrack(QFrame):
    """血条的槽与填充（画在 HpBar 里左侧的这块）。"""

    def __init__(self, owner: HpBar, parent=None) -> None:
        super().__init__(parent)
        self.owner = owner
        self.setObjectName("unit_hp_track")
        self.setMinimumWidth(70)

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(0.5, 2.5, self.width() - 1.0, self.height() - 5.0)
        painter.setPen(QPen(QColor(theme.BORDER), 1.0))
        painter.setBrush(QColor(theme.PANEL_ALT))
        painter.drawRoundedRect(rect, 4, 4)
        if self.owner.ratio > 0:
            fill = QRectF(rect.left() + 1, rect.top() + 1, (rect.width() - 2) * self.owner.ratio, rect.height() - 2)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.owner.color())
            painter.drawRoundedRect(fill, 3, 3)


def skill_line(skill: Dict[str, Any]) -> str:
    parts = ["%d AP / %d EP" % (skill["ap"], skill["ep"])]
    if skill["shape"] != "self":
        parts.append(SHAPE_NAMES.get(skill["shape"], skill["shape"]) + (str(skill["range"]) if skill["range"] else ""))
    for effect in skill["effects"]:
        if effect["op"] == "damage":
            parts.append("威力 %+d" % int(effect["power"]))
        elif effect["op"] == "heal":
            parts.append("回复 %d" % int(effect["amount"]))
        elif effect["op"] == "shield":
            parts.append("护盾 %d" % int(effect["amount"]))
        elif effect["op"] == "status" and effect.get("on") != "self":
            parts.append(STATUS_NAMES.get(str(effect["kind"]), "异常"))
        elif effect["op"] == "scout":
            parts.append("侦察 %d 格" % int(effect["max_targets"]))
        elif effect["op"] == "move_bonus":
            parts.append("移动 +%d" % int(effect["amount"]))
        elif effect["op"] == "restore_ep":
            parts.append("EP +%d" % int(effect["amount"]))
    if skill.get("no_counter"):
        parts.append("不触发反击")
    return " · ".join(parts)


class UnitPanel(QFrame):
    skillClicked = pyqtSignal(str)        # 技能 ID：点面板上的技能 = 在行动栏里选它

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("unit_panel")
        self.setProperty("panel", True)
        self.assets = assets
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)
        self.setMinimumHeight(120)
        head = QHBoxLayout()
        self.icon = QLabel()
        self.icon.setFixedSize(48, 48)
        self.icon.setAlignment(Qt.AlignCenter)
        self.title = label("", name="unit_name", wrap=True)
        head.addWidget(self.icon)
        head.addWidget(self.title, 1)
        layout.addLayout(head)
        self.hp = HpBar(self)
        layout.addWidget(self.hp)
        self.scroller = Scroller("unit_scroll")          # 技能多的时候（进化后 4 个）可以滚动
        self.body = label("", name="unit_body", wrap=True)
        self.scroller.box.addWidget(self.body)
        self.skills_box = QVBoxLayout()
        self.skills_box.setSpacing(3)
        self.scroller.box.addLayout(self.skills_box)
        self.scroller.box.addStretch(1)
        layout.addWidget(self.scroller, 1)
        self._buttons = []  # type: List[QPushButton]
        self._shown = None  # type: Optional[Tuple[Dict[str, Any], int, frozenset]]   # 上次画的是哪只单位（哪一份投影）
        self.clear()

    def clear(self) -> None:
        self.icon.setPixmap(QPixmap())
        self.title.setText("")
        self.body.setText("")
        self.hp.set_hp(0, 0)
        self._shown = None                # 也丢掉对上一份投影的引用
        self._drop_buttons()
        self.scroller.refit()

    def _drop_buttons(self) -> None:
        for button in self._buttons:
            self.skills_box.removeWidget(button)
            button.hide()
            button.setParent(None)       # 立刻从控件树里摘掉：clear() 之后控件树里不留带旧信息的按钮
            button.deleteLater()
        self._buttons = []

    def show_tile(self, lines: List[str]) -> None:
        """没有选中单位：显示悬停格的情报。"""
        self._shown = None
        self._drop_buttons()
        self.icon.setPixmap(QPixmap())
        self.title.setText(lines[0] if lines else "")
        self.body.setText("\n".join(lines[1:]))
        self.hp.set_hp(0, 0)
        self.scroller.refit()

    def show_unit(self, view: Dict[str, Any], unit: Dict[str, Any], usable) -> None:
        """一只己方单位。``usable``：现在有合法命令可用的技能 ID 集合。
        同一只单位、同一份投影、同样的可用技能就不重画：悬停换一格时这些并没有变。"""
        key = (view, int(unit["id"]), frozenset(usable))
        if self._shown is not None and self._shown[0] is view and self._shown[1:] == key[1:]:
            return
        self._shown = key
        self._drop_buttons()
        me = int(view["meta"]["viewer"])
        icon = self.assets.icon(unit["species_id"], 48)
        self.icon.setPixmap(icon if icon is not None else QPixmap())
        state = LIFE_NAMES.get(unit["life"], unit["life"])
        self.title.setText("<b>%s</b> · %s · %s<br><span style='color:%s'>%s · %s</span>" % (
            unit["name"], type_text(unit["types"]), ROLE_NAMES.get(unit["role"], unit["role"]),
            theme.SIDE_COLOR[me], side_name(me), state))
        statuses = " ".join("[%s]" % STATUS_NAMES.get(s["kind"], s["kind"]) for s in unit["statuses"])
        growth = ""
        if unit["evolves"] and not unit["eviolite"]:
            growth = "<br>可进化：" + "、".join("%s（%d XP + 进化石或 %d 碎片）" % (e["name"], e["xp_cost"], e["fragment_cost"])
                                            for e in unit["evolves"])
        elif unit["eviolite"]:
            growth = "<br>装备着进化辉石：不能进化"
        self.hp.set_hp(int(unit["hp"]), int(unit["max_hp"]))
        self.body.setText(
            "EP %s %d/%d · XP %d · RP %d<br>本轮主动行动 %d 次 · 护盾 %d %s%s" % (
                "◆" * unit["ep"] + "◇" * (unit["max_ep"] - unit["ep"]), unit["ep"], unit["max_ep"],
                unit["xp"], unit["rp"], unit["active_actions"], unit["shield"], statuses, growth))
        for skill in unit["skills"]:
            name = skill["name"] + ("（专属）" if skill["exclusive"] else "")
            button = QPushButton("%s\n%s" % (name, skill_line(skill)))
            button.setObjectName("skill_%s" % skill["id"])
            button.setMinimumHeight(40)
            button.setEnabled(skill["id"] in usable)
            button.clicked.connect(lambda _checked=False, sid=skill["id"]: self.skillClicked.emit(sid))
            self.skills_box.addWidget(button)
            self._buttons.append(button)
        self.scroller.refit()

    def tile_lines(self, view: Dict[str, Any], tile: int) -> List[str]:
        lines = [tile_intel_text(view, tile)]
        info = view["tiles"][tile]
        if info["own_unit"] is not None:
            unit = next((u for u in view["own_units"] if u["id"] == info["own_unit"]), None)
            if unit is not None:
                lines.append("己方：%s（%s）" % (unit["name"], LIFE_NAMES.get(unit["life"], unit["life"])))
        elif isinstance(info["occupant"], str):
            enemy = next((e for e in view["enemy_units"] if e["token"] == info["occupant"]), None)
            if enemy is not None:
                lines.append("可见的敌方单位：%s%s" % (enemy["name"] if enemy["species_known"] else "身份未知",
                                                   "（%s）" % enemy["token"]))
        return lines
