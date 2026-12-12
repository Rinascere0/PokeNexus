"""选秀屏（设计 06 §4）：左右阵容对照、中央候选池、12 手顺序条。

- 明牌：图标、名称、完整基础面板与技能
- 暗牌：只有"?"、定位、属性、移动类型；选中之后只向拥有者揭示
- 顺序条 A B B A A B B A A B B A（蓝 / 红）并高亮当前：已完成的收暗、当前实心、未来的只有描边
- 左右各六个阵容槽：己方看得见自己选到的名字（含暗牌），对方已选的暗牌只有"暗牌"两字与公开定位
- 底部固定确认按钮：单击只更新候选选中态，"就选这张"才提交
"""

from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPixmap
from PyQt5.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...core.actions import ActionKind, CommandOption
from .. import theme
from ..assets import AssetStore
from ..panels import Scroller, label
from ..panels.log_view import LogView
from ..settings import Settings
from ..view_model import ROLE_NAMES, get_registry, side_name, type_text

MOVEMENT_NAMES = {"land": "陆地", "water_walk": "水行", "fly": "飞行", "phase": "穿墙"}
CARD_WIDTH, CARD_HEIGHT, ICON = 252, 150, 44
ROSTER_WIDTH = 232
#: 窗口比这窄时收起两侧阵容（《UI 优化方案》§2.2：低宽度下候选池优先，不让确认按钮消失）
ROSTER_MIN_WIDTH = 1420


def skill_names(skill_ids: List[str]) -> List[str]:
    """技能 ID 写成给玩家看的技能名。"""
    skills = get_registry().skills
    return [skills[skill_id].name if skill_id in skills else skill_id for skill_id in skill_ids]


class SlotCard(QFrame):
    """一张槽卡。明牌：图标、名字、属性 · 定位 · 移动类型、面板、技能名；
    暗牌：只有"？"，以及选秀时对所有人公开的属性、定位、移动类型。"""

    clicked = pyqtSignal(int)

    def __init__(self, slot_id: int, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.slot_id = slot_id
        self.assets = assets
        self.setObjectName("slot_%d" % slot_id)
        self.setProperty("panel", True)
        self.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(ICON, ICON)
        self.icon.setAlignment(Qt.AlignCenter)
        self.name = label("", name="slot_name_%d" % slot_id, wrap=True)
        head.addWidget(self.icon)
        head.addWidget(self.name, 1)
        layout.addLayout(head)
        self.brief = label("", muted=True, wrap=True)
        self.stats = label("", wrap=True)
        self.skills = label("", muted=True, wrap=True)
        self.owner = label("", wrap=True)
        for widget in (self.brief, self.stats, self.skills, self.owner):
            layout.addWidget(widget)
        layout.addStretch(1)
        self.pickable = False
        self.selected = False
        self.ensurePolished()                     # 下面的高度要量字体
        self.clear()

    def content_height(self) -> int:
        """这张卡放得下它现在的文字需要多高（文字会换行；屏幕缩放越大，字越大，行也越多）。"""
        return max(CARD_HEIGHT, int(self.layout().heightForWidth(CARD_WIDTH)))

    def clear(self) -> None:
        self.icon.setPixmap(QPixmap())
        for widget in (self.name, self.brief, self.stats, self.skills, self.owner):
            widget.setText("")
        self.pickable, self.selected = False, False
        self.setCursor(Qt.ArrowCursor)
        self._style()

    def show_slot(self, slot: Dict[str, Any], pickable: bool) -> None:
        """``pickable``：现在轮到观看者，而且这张还没被选走。"""
        movement = MOVEMENT_NAMES.get(slot["movement"], slot["movement"])
        brief = "%s · %s · %s" % (type_text(slot["types"]), ROLE_NAMES.get(slot["role"], slot["role"]), movement)
        if slot.get("species_id") is not None:
            stats, rules = slot["stats"], get_registry()
            icon = self.assets.icon(slot["species_id"], ICON)
            self.icon.setPixmap(icon if icon is not None else QPixmap())
            self.name.setText("<b>%s</b>" % slot["name"])
            self.brief.setText("明牌 · " + brief)
            self.stats.setText("HP %d · ATK %d · ARM %d · MOV %d" % (
                stats["hp"], stats["atk"], stats["arm"], stats["mov"]))
            self.skills.setText("技能：" + "、".join(skill_names(slot["skills"])))
        else:
            self.icon.setPixmap(QPixmap())
            self.name.setText("<b>？ 暗牌</b>")
            self.brief.setText(brief)
            self.stats.setText("")
            self.skills.setText("选中后只有你知道它是谁")
        self.pickable = pickable
        if slot["owner"] is not None:
            self.owner.setText("<span style='color:%s'>%s 已选</span>" % (
                theme.SIDE_COLOR[slot["owner"]], side_name(slot["owner"])))
        self.setCursor(Qt.PointingHandCursor if pickable else Qt.ArrowCursor)
        self._style()

    def select(self, selected: bool) -> None:
        self.selected = selected
        self._style()

    def _style(self) -> None:
        if self.selected:
            self.setStyleSheet("#slot_%d { border: 2px solid %s; background: %s; }"
                               % (self.slot_id, theme.ACCENT, theme.RAISED))
        elif self.pickable:
            self.setStyleSheet("#slot_%d { border: 1px solid %s; } #slot_%d:hover { border: 2px solid #9fb0cc; }"
                               % (self.slot_id, theme.BORDER, self.slot_id))
        else:
            self.setStyleSheet("")

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self.pickable and event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.slot_id)


class RosterPanel(QFrame):
    """一侧的阵容：六个槽位，已选的写名字（暗牌只写"暗牌"与公开定位），未选的留待选占位。"""

    def __init__(self, side: int, parent=None) -> None:
        super().__init__(parent)
        self.side = side
        self.setObjectName("draft_roster_%d" % side)
        self.setProperty("panel", True)
        self.setFixedWidth(ROSTER_WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(4)
        self.heading = label("", name="roster_title_%d" % side)
        self.heading.setProperty("heading", True)
        outer.addWidget(self.heading)
        self.rows = [label("", name="roster_%d_row_%d" % (side, index), wrap=True) for index in range(6)]
        for row in self.rows:
            outer.addWidget(row)
        outer.addStretch(1)
        self.summary = label("", name="roster_summary_%d" % side, muted=True, small=True, wrap=True)
        outer.addWidget(self.summary)

    def set_roster(self, picks: List[int], slots: List[Dict[str, Any]], picks_text: str) -> None:
        by_id = dict((int(slot["unit_id"]), slot) for slot in slots)
        count = 0
        for index, row in enumerate(self.rows):
            if index < len(picks):
                slot = by_id[int(picks[index])]
                count += 1
                if slot.get("species_id") is not None:
                    text = "<b>%s</b><br><span style='color:%s'>%s · %s</span>" % (
                        slot["name"], theme.MUTED, type_text(slot["types"]),
                        ROLE_NAMES.get(slot["role"], slot["role"]))
                else:
                    text = "<b>暗牌</b><br><span style='color:%s'>%s · %s</span>" % (
                        theme.MUTED, type_text(slot["types"]), ROLE_NAMES.get(slot["role"], slot["role"]))
                row.setText(text)
            else:
                row.setText("<span style='color:%s'>— 待选 —</span>" % theme.MUTED)
        self.heading.setText("<span style='color:%s'>%s阵容 %d/6</span>" % (
            theme.SIDE_COLOR[self.side], side_name(self.side), count))
        self.summary.setText(picks_text)

    def clear(self) -> None:
        """交接前：上一位玩家选到的暗牌名字不能留在屏上。"""
        self.heading.setText("")
        self.summary.setText("")
        for row in self.rows:
            row.setText("")


class DraftScreen(QWidget):
    submitRequested = pyqtSignal(object)        # GameAction
    presentationDone = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("draft_screen")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)
        head = QHBoxLayout()
        self.title = label("", name="draft_title")
        head.addWidget(self.title, 1)
        order = QHBoxLayout()
        order.setSpacing(4)
        self.order_labels = []  # type: List[QLabel]
        for index in range(12):
            cell = QLabel("·")
            cell.setObjectName("order_%d" % index)
            cell.setAlignment(Qt.AlignCenter)
            cell.setFixedSize(30, 24)
            order.addWidget(cell)
            self.order_labels.append(cell)
        head.addLayout(order)
        outer.addLayout(head)
        middle = QHBoxLayout()
        middle.setSpacing(10)
        self.blue_roster = RosterPanel(0)
        self.red_roster = RosterPanel(1)
        middle.addWidget(self.blue_roster)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.cards = []  # type: List[SlotCard]
        for slot_id in range(12):
            card = SlotCard(slot_id, assets)
            card.clicked.connect(self.select_slot)
            grid.addWidget(card, slot_id // 4, slot_id % 4)
            self.cards.append(card)
        center = QWidget()
        center.setLayout(grid)
        pool = Scroller("draft_scroll")
        pool.box.addWidget(center)
        middle.addWidget(pool, 1)
        middle.addWidget(self.red_roster)
        outer.addLayout(middle, 1)
        bottom = QHBoxLayout()
        self.mine = label("", name="draft_mine", wrap=True)
        self.theirs = label("", name="draft_theirs", muted=True, wrap=True)
        self.mine.setMinimumWidth(200)
        bottom.addWidget(self.mine, 1)
        bottom.addWidget(self.theirs, 1)
        self.confirm = QPushButton("就选这张")
        self.confirm.setObjectName("draft_confirm")
        self.confirm.setProperty("primary", True)
        self.confirm.setEnabled(False)
        self.confirm.clicked.connect(lambda: self.confirm_pick())
        bottom.addWidget(self.confirm)
        outer.addLayout(bottom)
        self.reveal = label("", name="draft_reveal", wrap=True)
        self.reveal.setStyleSheet("padding: 6px; border: 1px solid %s; border-radius: 8px;" % theme.ACCENT)
        self.reveal.setVisible(False)
        reveal_row = QHBoxLayout()
        reveal_row.addWidget(self.reveal, 1)
        self.reveal_ok = QPushButton("知道了")
        self.reveal_ok.setObjectName("reveal_ok")
        self.reveal_ok.setVisible(False)
        self.reveal_ok.clicked.connect(lambda: self.presentationDone.emit())
        reveal_row.addWidget(self.reveal_ok)
        outer.addLayout(reveal_row)
        self.log = LogView()
        self.log.setFixedHeight(84)
        outer.addWidget(self.log)
        self.view = None  # type: Optional[Dict[str, Any]]
        self.viewer = None  # type: Optional[int]
        self.options = []  # type: List[CommandOption]
        self.selected = None  # type: Optional[int]
        self.interactive = False
        self.clear()

    # ------------------------------------------------------------------ 生命周期
    def clear(self) -> None:
        """交接前：卡面、阵容、记录、日志全部清空（暗牌身份、手牌一类的私有信息不能留在屏上）。"""
        self.view, self.viewer, self.options, self.selected, self.interactive = None, None, [], None, False
        self.log.clear()
        self.blue_roster.clear()
        self.red_roster.clear()
        self.reset()

    def reset(self) -> None:
        """换一份投影：卡面与选牌状态重画（同一玩家连着选两次时，上一次的选中不能留着）。
        日志留着——它只属于当前这位观看者。"""
        self.selected = None
        self.title.setText("")
        self.mine.setText("")
        self.theirs.setText("")
        self.reveal.setText("")
        self.reveal.setVisible(False)
        self.reveal_ok.setVisible(False)
        self.confirm.setEnabled(False)
        for cell in self.order_labels:
            cell.setText("·")
            cell.setStyleSheet("")
        for card in self.cards:
            card.clear()

    def set_view(self, view: Dict[str, Any], options: List[CommandOption], interactive: bool) -> None:
        viewer = int(view["meta"]["viewer"])
        if viewer != self.viewer:
            self.clear()                       # 换了观看者：上一位的日志不能留
        self.viewer, self.view, self.options, self.interactive = viewer, view, list(options), interactive
        self.reset()
        draft = view["draft"]
        if draft is None:
            return
        current = draft["current_player"]
        self.title.setText("选秀 · 第 %d / 12 手 · %s" % (
            min(draft["index"] + 1, 12), "轮到 %s" % side_name(current) if current is not None else "已结束"))
        self._show_order(draft)
        for slot in draft["slots"]:
            self.cards[int(slot["unit_id"])].show_slot(slot, interactive and slot["owner"] is None and current == viewer)
        height = max(card.content_height() for card in self.cards)     # 十二张卡一样高，排得整齐
        for card in self.cards:
            card.setFixedHeight(height)
        self._show_rosters(draft)
        self._fit_rosters()

    def _show_order(self, draft: Dict[str, Any]) -> None:
        """顺序条：已完成的手次收暗、当前实心、未来的只有描边——不只用红蓝文字表达进行到哪了。"""
        index = int(draft["index"])
        for position, cell in enumerate(self.order_labels):
            side = draft["order"][position] if position < len(draft["order"]) else None
            cell.setText(side_name(side)[0])
            base = QColor(theme.SIDE_COLOR[side])
            if position == index:
                cell.setStyleSheet("background: %s; color: #10141c; font-weight: bold; border: 2px solid %s;"
                                   " border-radius: 6px;" % (base.name(), theme.TEXT))
            elif position < index:
                dim = QColor(base)
                dim.setAlpha(90)
                cell.setStyleSheet("background: rgba(%d, %d, %d, %d); color: rgba(16, 20, 28, 200);"
                                   " border-radius: 6px;" % (dim.red(), dim.green(), dim.blue(), dim.alpha()))
            else:
                cell.setStyleSheet("color: %s; border: 1px solid %s; border-radius: 6px;"
                                   % (base.name(), theme.BORDER))

    def _show_rosters(self, draft: Dict[str, Any]) -> None:
        mine = "你的选择：" + self._pick_names(draft, draft["your_picks"])
        theirs = "对方已选：" + self._pick_names(draft, draft["opponent_picks"])
        self.blue_roster.set_roster(list(draft["your_picks"]), draft["slots"], mine)
        self.red_roster.set_roster(list(draft["opponent_picks"]), draft["slots"], theirs)
        # 下方一行汇总照旧（测试读它的文字；窄窗口收起阵容时它还在）
        self.mine.setText(mine)
        self.theirs.setText(theirs)

    def _pick_names(self, draft: Dict[str, Any], picks) -> str:
        by_id = dict((int(slot["unit_id"]), slot) for slot in draft["slots"])
        return "、".join(by_id[int(u)]["name"] if by_id[int(u)].get("species_id") else "暗牌" for u in picks) or "—"

    def _fit_rosters(self) -> None:
        """窄窗口收起两侧阵容：候选池与确认按钮优先（《UI 优化方案》§2.2）。"""
        narrow = self.width() < ROSTER_MIN_WIDTH
        self.blue_roster.setVisible(not narrow)
        self.red_roster.setVisible(not narrow)

    def resizeEvent(self, _event) -> None:  # type: ignore[override]
        self._fit_rosters()

    # ------------------------------------------------------------------ 交互
    def select_slot(self, slot_id: int) -> None:
        if not self.interactive or self.view is None:
            return
        self.selected = slot_id if self.selected != slot_id else None
        for card in self.cards:
            card.select(card.slot_id == self.selected)
        self.confirm.setEnabled(self.selected is not None and any(
            o.action.kind == ActionKind.DRAFT_PICK and int(o.action.payload["slot"]) == self.selected
            for o in self.options))

    def confirm_pick(self) -> None:
        if self.selected is None or not self.interactive:
            return
        for option in self.options:
            if option.action.kind == ActionKind.DRAFT_PICK and int(option.action.payload["slot"]) == self.selected:
                self.interactive = False
                self.submitRequested.emit(option.action)
                return

    def apply_settings(self, settings: Settings) -> None:
        self.log.set_font_size(settings.log_font_size)

    def present(self, events, reveal: Optional[Dict[str, Any]]) -> None:
        """播报一次选择。选中暗牌时先把"你选中了…"给本人看，他点"知道了"之后再交接。"""
        self.log.append(ev.text for ev in events)
        if reveal:
            stats = reveal["stats"]
            self.reveal.setText("<b>你选中了 %s</b>　%s · %s · %s<br>HP %d · ATK %d · ARM %d · MOV %d · 技能：%s" % (
                reveal["name"], type_text(reveal["types"]), ROLE_NAMES.get(reveal["role"], reveal["role"]),
                MOVEMENT_NAMES.get(reveal["movement"], reveal["movement"]), stats["hp"], stats["atk"], stats["arm"],
                stats["mov"], "、".join(skill_names(reveal["skills"]))))
            self.reveal.setVisible(True)
            self.reveal_ok.setVisible(True)
            return
        self.presentationDone.emit()
