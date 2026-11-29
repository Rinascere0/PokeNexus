"""行动栏（设计 06 §2、§3）：列出选中的单位（以及不归属单位的行动）在当前投影下的全部合法行动
及**最终费用**（含疲劳、减免）。费用直接取自引擎给出的合法命令，界面不自己算。

点一个按钮之后发生什么，由行动的类型决定：
- 要在棋盘上选目标的（移动、侦察、探索、强袭、带方向的技能、唤醒）→ ``targetRequested``
- 只有一种做法的（蓄力、警戒、共鸣、抽卡……）→ ``optionRequested``：对局屏弹出确认气泡
- 有多种做法的（进化的分支与支付方式、学习机替换谁、专精项、链接、卡牌的目标、弃牌转换、
  多条路线的宣言）→ ``choiceRequested``：对局屏弹出选择对话框

结束轮次是单独的按钮；只有引擎给出 END 命令时才可点。CHOOSE（强化 / 裂隙 / 战场惯性）与 END
不列成按钮，由对局屏单独处理。行动可能很多，所以按钮放在滚动区里。
"""

from typing import Any, Dict, List, Optional, Tuple

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QPushButton, QVBoxLayout

from ...core.actions import CommandOption
from ...core.enums import ActionKind as Kind
from ..targeting import BOARD_KINDS
from ..view_model import cost_text, option_title, skill_of
from . import PanelBase, Scroller, label

CHOICE_KINDS = frozenset((Kind.EVOLVE, Kind.LEARN, Kind.SPECIALIZE, Kind.LINK, Kind.PLAY_CARD,
                          Kind.DISCARD_FOR_ENERGY))
_Group = Tuple[Kind, Optional[str]]       # (行动类型, 技能 ID)
BUTTON_HEIGHT = 40


class ActionBar(PanelBase):
    targetRequested = pyqtSignal(object, object, object)   # kind, unit_id, skill_id
    optionRequested = pyqtSignal(object)                   # CommandOption
    choiceRequested = pyqtSignal(object, object)           # kind, unit_id
    endRequested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__("行动", "action_bar", parent, stretch=False)
        self.setMinimumHeight(150)
        self.hint = label("", name="action_hint", muted=True, wrap=True)
        self.body.addWidget(self.hint)
        self.scroller = Scroller("action_scroll")
        self.unit_box = QVBoxLayout()
        self.unit_box.setSpacing(3)
        self.scroller.box.addLayout(self.unit_box)
        self.scroller.box.addWidget(label("玩家行动", name="action_player_heading", muted=True))
        self.player_box = QVBoxLayout()
        self.player_box.setSpacing(3)
        self.scroller.box.addLayout(self.player_box)
        self.scroller.box.addStretch(1)
        self.body.addWidget(self.scroller, 1)
        self.end = QPushButton("结束轮次")
        self.end.setObjectName("end_turn")
        self.end.setProperty("danger", True)
        self.end.setToolTip("结束后本轮不能再行动，剩余的 AP 不保留（Esc 取消未提交的选择）")
        self.end.clicked.connect(lambda: self.endRequested.emit())
        self.body.addWidget(self.end)
        self._buttons = []  # type: List[Tuple[QPushButton, QVBoxLayout]]
        self.unit_id = None  # type: Optional[int]
        self.usable_skills = set()  # type: set
        self.view = None  # type: Optional[Dict[str, Any]]   # 当前投影（交接时随 clear() 丢掉）
        self.options = []  # type: List[CommandOption]
        self.interactive = False

    def clear(self) -> None:
        for button, box in self._buttons:
            box.removeWidget(button)
            button.hide()
            button.setParent(None)       # 立刻从控件树里摘掉：clear() 之后控件树里不留带旧信息的按钮
            button.deleteLater()
        self._buttons = []
        self.hint.setText("")
        self.end.setEnabled(False)
        self.unit_id, self.usable_skills = None, set()
        self.view, self.options, self.interactive = None, [], False
        self.scroller.refit()

    def set_context(self, view: Dict[str, Any], options: List[CommandOption], unit_id: Optional[int],
                    interactive: bool) -> None:
        self.clear()
        self.unit_id = unit_id
        self.view, self.options, self.interactive = view, list(options), interactive
        # 只有引擎给出 END 命令时才能结束（待选择、强化三选一的时候没有这个命令）
        self.end.setEnabled(interactive and any(o.action.kind == Kind.END for o in options))
        self.hint.setText("点击棋盘上的己方单位，列出它能做的行动" if unit_id is None
                          else "点按钮后在棋盘上选目标 · Esc / 右键取消")
        self.usable_skills = set(o.action.skill_id for o in options
                                 if o.action.kind == Kind.SKILL and o.action.unit_id == unit_id)
        if unit_id is not None:
            for (kind, skill_id), group in _groups(options, unit_id).items():
                self._add(view, kind, skill_id, group, interactive)
        for (kind, skill_id), group in _groups(options, None).items():      # 不归属单位的行动
            self._add(view, kind, skill_id, group, interactive)
        self.scroller.refit()

    def activate_skill(self, skill_id: str) -> None:
        """单位面板上点了一个技能：等同于点行动栏里对应的按钮。"""
        for (kind, listed), group in _groups(self.options, self.unit_id).items():
            if kind == Kind.SKILL and listed == skill_id:
                self._activate(kind, listed, group)
                return

    def button_names(self) -> List[str]:
        return [button.objectName() for button, _box in self._buttons]

    def buttons(self) -> List[Tuple[QPushButton, Optional[int]]]:
        """行动栏里现在的按钮，连同它归属的单位 ID（不归属单位的为 None）。"""
        return [(button, self.unit_id if box is self.unit_box else None) for button, box in self._buttons]

    # ------------------------------------------------------------------ 内部
    def _add(self, view: Dict[str, Any], kind: Kind, skill_id: Optional[str], group: List[CommandOption],
             interactive: bool) -> None:
        first = group[0]
        button = QPushButton("%s\n%s" % (option_title(first, view), cost_text(first)))
        button.setObjectName("action_%s%s" % (kind.name.lower(), "_" + skill_id if skill_id else ""))
        button.setMinimumHeight(BUTTON_HEIGHT)      # 两行文字；滚动区再挤也不能把按钮压成一条线
        button.setEnabled(interactive)
        button.setToolTip(option_title(first, view))
        button.clicked.connect(lambda _checked=False: self._activate(kind, skill_id, group))
        box = self.unit_box if first.action.unit_id is not None else self.player_box
        box.addWidget(button)
        self._buttons.append((button, box))

    def _activate(self, kind: Kind, skill_id: Optional[str], group: List[CommandOption]) -> None:
        if not self.interactive:
            return
        first = group[0]
        skill = skill_of(self.view, first.action.unit_id, skill_id) if self.view else None
        shape = skill["shape"] if skill else ""
        if kind in CHOICE_KINDS or (kind == Kind.SKILL and shape == "global"):
            self.choiceRequested.emit(kind, first.action.unit_id)
        elif kind in BOARD_KINDS:
            self.targetRequested.emit(kind, first.action.unit_id, skill_id)
        elif len(group) > 1:                    # 不该发生：不是选目标却有几种做法，也让玩家选
            self.choiceRequested.emit(kind, first.action.unit_id)
        else:
            self.optionRequested.emit(first)


def _groups(options: List[CommandOption], unit_id: Optional[int]) -> Dict[_Group, List[CommandOption]]:
    grouped = {}  # type: Dict[_Group, List[CommandOption]]
    for option in options:
        action = option.action
        if action.unit_id != unit_id or action.kind in (Kind.END, Kind.CHOOSE):
            continue                # END 是那个按钮；CHOOSE（强化 / 裂隙 / 战斗惯性）由对局屏单独处理
        grouped.setdefault((action.kind, action.skill_id if action.kind == Kind.SKILL else None),
                           []).append(option)
    return grouped
