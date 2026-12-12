"""对局屏（设计 06 §2、§3）：棋盘与图例、顶栏、胜利进度、单位面板、行动栏、手牌、日志，以及可以展开的情报手册。

界面只做三件事：
- 把 PlayerView 画出来；
- 把"点了哪个按钮、点了哪一格"翻译成引擎给出的合法命令之一，经确认气泡提交；
- 把 ViewerEvent 演出来。

它不做任何规则判断——合法目标、费用、预览全部来自 ``options``（引擎给的合法命令）与投影。

交互：点己方单位 → 行动栏列出它的行动 → 点一个行动，棋盘高亮合法目标 → 悬停看费用与已知信息预览
→ 左键目标弹出确认气泡 → 再点同一格或按 Enter 提交。Esc、右键取消未提交的选择。
输入锁定的两个时候：播报动画期间（``interactive=False``）、提交之后到下一份投影到达之前。
"""

from typing import Any, Dict, List, Optional, Tuple

from PyQt5.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..animator import Animator
from ..assets import AssetStore
from ..board.board_view import BoardView
from ...core.actions import CommandOption
from ...core.enums import ActionKind as Kind
from ..panels import label
from ..panels.action_bar import ActionBar
from ..panels.hand_view import HandView
from ..panels.handbook_view import HandbookView, board_legend, map_terrains
from ..panels.hud import HudBar
from ..panels.log_view import LogView
from ..panels.roster_panel import RosterPanel
from ..panels.unit_panel import UnitPanel
from ..settings import Settings
from ..view_model import (BoardModel, build_board, debug_overlay, event_lines, get_registry, own_powers_lines, unit_of,
                          unit_texts)
from ..battle_text import choice_title, describe, enemy_lines, pick_line
from .choice_dialogs import choose_augment, pick_option
from .confirm_bubble import ConfirmBubble
from ..targeting import footprint, group_of, momentum_skip, momentum_tiles, path_of, start_targeting, target_tile

#: 右侧操作台的宽度（与底部工具区对齐）
CONSOLE_WIDTH = 392


class BattleScreen(QWidget):
    submitRequested = pyqtSignal(object)        # GameAction
    presentationDone = pyqtSignal()
    saveRequested = pyqtSignal()
    exportRequested = pyqtSignal()              # 导出回放（开发菜单）
    debugToggled = pyqtSignal(bool)             # 全图调试（开发菜单）
    settingsRequested = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None, choose=None, pick=None) -> None:
        super().__init__(parent)
        self.setObjectName("battle_screen")
        self.choose = choose if choose is not None else choose_augment     # 强化 / 裂隙的选择框
        self.pick = pick if pick is not None else pick_option             # "从几项里选一项"
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 8)
        root.setSpacing(6)
        self.hud = HudBar()
        self.hud.settings.clicked.connect(lambda: self.settingsRequested.emit())
        root.addWidget(self.hud)
        middle = QHBoxLayout()
        middle.setSpacing(8)
        # 左栏：己方伙伴名单与胜利进度；窄窗口放不下棋盘时整体收起（见 _refit_roster）
        self.roster = RosterPanel(assets)
        self.roster.unitSelected.connect(self._roster_pick)
        middle.addWidget(self.roster)
        board_column = QVBoxLayout()                 # 棋盘 + 它下面的一行图例
        board_column.setContentsMargins(0, 0, 0, 0)
        board_column.setSpacing(2)
        self.board = BoardView(assets)
        self.board.tileClicked.connect(self._tile_clicked)
        self.board.tileHovered.connect(self._hovered)
        self.board.hoverLeft.connect(self._hover_left)
        board_column.addWidget(self.board, 1)
        self.legend = label(board_legend(map_terrains(get_registry())), name="board_legend", muted=True, wrap=True,
                            small=True)
        board_column.addWidget(self.legend)
        middle.addLayout(board_column, 1)
        # 右侧操作台（《UI 优化方案》§4.2）：单位面板、行动栏、固定在底部的上下文与工具。
        # 不再整栏滚动：常用操作区始终可见，滚动只发生在行动栏内部——整个详情区最多一个滚动容器
        self.side = QWidget()
        self.side.setMinimumWidth(CONSOLE_WIDTH - 6)
        self.side.setMaximumWidth(CONSOLE_WIDTH + 4)
        column = QVBoxLayout(self.side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.unit_panel = UnitPanel(assets)
        self.unit_panel.setMinimumHeight(118)
        self.action_bar = ActionBar()
        self.action_bar.setMinimumHeight(150)
        column.addWidget(self.unit_panel, 0)
        column.addWidget(self.action_bar, 1)
        context = QWidget()
        context_box = QVBoxLayout(context)
        context_box.setContentsMargins(0, 0, 0, 0)
        context_box.setSpacing(4)
        self.hint = label("", name="battle_hint", wrap=True)
        self.hint.setAlignment(Qt.AlignTop)
        context_box.addWidget(self.hint, 1)
        row = QHBoxLayout()
        self.skip = QPushButton("跳过动画")
        self.save = QPushButton("保存")
        self.export = QPushButton("导出回放")
        self.debug = QCheckBox("全图调试")
        self.choice_button = QPushButton("做出选择")
        for button, name in ((self.skip, "skip_animation"), (self.save, "battle_save"),
                             (self.export, "export_replay"), (self.choice_button, "battle_choice")):
            button.setObjectName(name)
            row.addWidget(button)
        self.debug.setObjectName("debug_map")
        row.addWidget(self.debug)
        self.skip.clicked.connect(lambda: self.animator.skip())
        self.save.clicked.connect(lambda: self.saveRequested.emit())
        self.export.clicked.connect(lambda: self.exportRequested.emit())
        self.debug.toggled.connect(lambda on: self.debugToggled.emit(on))
        self.choice_button.clicked.connect(self._choice_button)
        context_box.addLayout(row)
        column.addWidget(context, 0)
        middle.addWidget(self.side)
        self.handbook = HandbookView(get_registry().ruleset)
        self.handbook.hide()                         # 顶栏的"情报手册"按钮按下去才展开
        self.hud.handbook.toggled.connect(self.handbook.setVisible)
        self.hud.handbook.toggled.connect(lambda _checked: self._refit_roster())
        middle.addWidget(self.handbook)
        root.addLayout(middle, 1)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        # 底部一排：手牌（横排卡片）与战报（《UI 优化方案》§4.3）
        self.hand = HandView()
        self.hand.setMinimumWidth(420)
        bottom.addWidget(self.hand, 5)
        self.log = LogView()
        self.log.setFixedHeight(132)
        bottom.addWidget(self.log, 6)
        root.addLayout(bottom)
        # ---- 不是布局里的控件
        self.bubble = ConfirmBubble(self)
        self.bubble.confirmed.connect(self._confirm)
        self.bubble.cancelled.connect(self.cancel)
        self.animator = Animator(self.board, self)
        self.animator.finished.connect(self._presented)
        # ---- 面板之间的信号
        self.action_bar.targetRequested.connect(self._request_target)
        self.action_bar.optionRequested.connect(self._ask_option)
        self.action_bar.choiceRequested.connect(self._choice)
        self.action_bar.endRequested.connect(self._end)
        self.unit_panel.skillClicked.connect(self.action_bar.activate_skill)
        self.hand.cardClicked.connect(self._card)
        # ---- 状态
        self.view = None  # type: Optional[Dict[str, Any]]
        self.viewer = None  # type: Optional[int]
        self.options = []  # type: List[CommandOption]
        self.interactive = False
        self.notice = ""               # 主窗口给的提示（"AI 思考中"……），显示在顶栏
        self.selected = None  # type: Optional[int]              # 选中的己方单位 ID
        self.targeting = None                                        # 正在为某个行动选目标
        self.momentum = {}  # type: Dict[int, CommandOption]       # 战斗惯性：可以免费移到的格 → 命令
        self.pending = None  # type: Optional[CommandOption]       # 确认气泡里的命令
        self.hover = None  # type: Optional[int]
        self._pending_tile = None  # type: Optional[int]
        self._before = BoardModel()                                 # 上一份板面（动画要用）
        self._debug_spec = None  # type: Optional[Dict[str, Any]]   # 全图调试的真值视图
        self._choice_open = False
        self._panels = None  # type: Optional[Tuple[Any, ...]]   # 面板上一次画的时候用的输入（见 _show_panels）
        self.clear()

    # ------------------------------------------------------------------ 对外
    def clear(self) -> None:
        """抹掉屏上的一切：投影、日志、手牌、板面、未提交的选择。换观看者之前必须调用——
        日志与手牌里是上一位玩家的私有信息。"""
        self.view, self.viewer, self.options, self.interactive = None, None, [], False
        self.selected, self.targeting, self.pending, self.hover, self._pending_tile = None, None, None, None, None
        self.momentum = {}
        self._before = BoardModel()
        self._debug_spec = None
        self._choice_open = False
        self._panels = None                          # 清空之后面板必须重画
        self.animator.abort()
        self.bubble.hide()
        self.board.clear()
        self.hud.clear()
        self.roster.clear()
        self.unit_panel.clear()
        self.action_bar.clear()
        self.hand.clear()
        self.handbook.clear()               # "你的情报"是上一位玩家的私有信息；手册其余部分是公开的规则
        self.log.clear()
        self.hint.setText("")

    def set_view(self, view: Dict[str, Any], options: List[CommandOption], interactive: bool) -> None:
        """换上当前观看者的投影。``interactive`` 为 True 时轮到他行动（``options`` 是他能提交的命令）。"""
        viewer = int(view["meta"]["viewer"])
        same = self.viewer == viewer
        self._before = self.board.model if same else BoardModel()
        if not same:
            self.clear()
        self.view, self.viewer, self.options, self.interactive = view, viewer, list(options), interactive
        if unit_of(view, self.selected) is None:
            self.selected = None
        self.targeting, self.pending, self.hover = None, None, None      # 新的投影：没提交的选择一律作废
        self.bubble.hide()
        self.board.set_model(build_board(view), viewer)
        self.momentum = momentum_tiles(self.options)
        self.choice_button.setVisible(False)
        self._refit_roster()
        self._refresh()
        if interactive and self._choice_kind() is not None and not self._choice_open:
            self._choice_open = True
            QTimer.singleShot(0, self._open_choice)       # 等这一轮刷新结束再弹出，不在刷新途中开模态框

    def present(self, events, _reveal: Optional[Dict[str, Any]] = None) -> None:
        """播报一批事件。``self._before`` 是这条命令之前的板面（击倒的单位只能从那里知道倒在哪里）。"""
        self.log.append(event_lines(events))
        before, self._before = self._before, BoardModel()
        self.animator.play(events, before)

    def set_notice(self, text: str) -> None:
        self.notice = text
        self.hud.set_status(text)

    def set_debug_view(self, spec: Optional[Dict[str, Any]]) -> None:
        """全图调试（开发菜单）：``spec`` 是真值的全知视图，None 表示关掉。"""
        self._debug_spec = spec
        self._apply_debug()

    def set_developer(self, enabled: bool) -> None:
        self.export.setVisible(enabled)
        self.debug.setVisible(enabled)

    def apply_settings(self, settings: Settings) -> None:
        self.animator.enabled = settings.animations
        self.animator.speed = settings.animation_speed
        self.board.show_coordinates = settings.show_coordinates
        self.log.set_font_size(settings.log_font_size)

    def targeting_tiles(self) -> List[int]:
        """现在可以点的格（测试与提示用）。"""
        return sorted(self.targeting.tiles) if self.targeting is not None else sorted(self.momentum)

    def tile_center(self, tile: int) -> QPoint:
        """某一格在整屏坐标系里的中心（测试里往这里点鼠标）。"""
        return self.board.mapTo(self, self.board.tile_rect(tile).center().toPoint())

    @property
    def choice_pending(self) -> bool:
        """现在是不是正等着玩家做强化 / 裂隙的选择。"""
        return self._choice_kind() is not None

    # ------------------------------------------------------------------ 棋盘
    def _tile_clicked(self, tile: int, button: int) -> None:
        if self.view is None:
            return
        if button == Qt.RightButton:
            self.cancel()
        elif button != Qt.LeftButton:
            return
        elif self.pending is not None:
            if tile == self._pending_tile:
                self._confirm()                  # 再点一次同一格 = 确认
        elif not self.interactive:
            self._inspect(tile)
        elif self.targeting is not None:
            choices = self.targeting.choices_at(tile)
            if len(choices) > 1:
                self._ask_one_of(choices, tile)  # 同一格有几种做法（例如从不同位置探索它）：先选是哪一种
            elif choices:
                self._ask(choices[0], tile)
            else:
                self._inspect(tile)
        elif tile in self.momentum:
            self._ask(self.momentum[tile], tile)
        else:
            self._inspect(tile)

    def _ask_one_of(self, choices: List[CommandOption], tile: int) -> None:
        """点了目标格，但它对应好几条合法命令：列出每一条（目标、路线、费用），选定再进确认气泡。
        取消的话还留在选目标的状态，可以换一格，也可以 Esc 退出去。"""
        index = self.pick("这一格有几种做法", [pick_line(o, self.view) for o in choices], "pick_target", self)
        if index is not None and 0 <= index < len(choices):
            self._ask(choices[index], tile)

    def _inspect(self, tile: int) -> None:
        unit = self.board.model.unit_at(tile)
        if unit is not None and unit.owner == self.viewer and unit.unit_id is not None:
            self.selected = unit.unit_id
        else:
            self.selected = None
        self.hover = tile
        self._refresh()

    def _hovered(self, tile: int) -> None:
        self.hover = tile
        self._refresh()

    def _hover_left(self) -> None:
        self.hover = None
        self._refresh()

    # ------------------------------------------------------------------ 下令
    def _request_target(self, kind: Kind, unit_id: Optional[int], skill_id: Optional[str]) -> None:
        """行动栏：要在棋盘上选目标的行动。"""
        targeting = start_targeting(self.options, kind, unit_id, skill_id)
        if not self.interactive or self.view is None or targeting is None:
            return
        self.pending, self.momentum = None, {}
        if targeting.tiles:
            self.targeting = targeting
            self._refresh()
            self.board.setFocus()
        else:
            self._ask(group_of(self.options, kind, unit_id, skill_id)[0], None)

    def _ask_option(self, option: CommandOption) -> None:
        self._ask(option, None)

    def _choice(self, kind: Kind, unit_id: Optional[int]) -> None:
        group = group_of(self.options, kind, unit_id)
        if not self.interactive or not group:
            return
        self.targeting, self.pending = None, None
        if len(group) == 1:
            self._ask(group[0], None)
            return
        index = self.pick(choice_title(kind), [pick_line(o, self.view) for o in group], "pick_dialog", self)
        if index is not None and 0 <= index < len(group):
            self._ask(group[index], None)

    def _card(self, instance: int) -> None:
        """手牌区点了一张牌：只看用这张牌的合法命令（用卡要选合法单位）。"""
        group = [o for o in self.options
                 if o.action.card_instance_id == instance and o.action.kind in (Kind.PLAY_CARD, Kind.LEARN,
                                                                                 Kind.DISCARD_FOR_ENERGY)]
        if not self.interactive or not group:
            return
        self.targeting, self.pending = None, None
        if len(group) == 1:
            self._ask(group[0], None)
            return
        index = self.pick("用「%s」：选一种用法" % self._card_name(instance),
                          [pick_line(o, self.view) for o in group], "pick_card", self)
        if index is not None and 0 <= index < len(group):
            self._ask(group[index], None)

    def _card_name(self, instance: int) -> str:
        for card in self.view["you"]["hand"]:
            if card["instance"] == instance:
                return card["name"]
        return ""

    def _end(self) -> None:
        """结束轮次。还有 AP 时先确认（气泡里写明剩下的 AP 不保留）。"""
        end = next((o for o in self.options if o.action.kind == Kind.END), None)
        if end is None or not self.interactive:
            return
        self._ask(end, None)

    def _ask(self, option: CommandOption, tile: Optional[int]) -> None:
        """弹出确认气泡。"""
        self.pending, self._pending_tile = option, target_tile(option) if tile is None else tile
        self.bubble.show_option(describe(option, self.view))
        self._place_bubble()
        self._refresh()

    def _confirm(self) -> None:
        option = self.pending
        if option is None or not self.interactive:
            return
        self.pending, self.targeting, self.momentum = None, None, {}
        self.bubble.hide()
        self.interactive = False                 # 提交之后、下一份投影到达之前，不再接受输入
        self._refresh()
        self.submitRequested.emit(option.action)

    def cancel(self) -> None:
        """Esc / 右键：放弃未提交的选择，从最具体的一层开始退。不影响任何状态。"""
        if self.pending is not None:
            self.pending = None
            self.bubble.hide()
        elif self.targeting is not None:
            self.targeting = None
        elif self.selected is not None:
            self.selected = None
        self._refresh()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() == Qt.Key_Escape:
            self.cancel()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.pending is not None:
            self._confirm()
        else:
            event.ignore()

    def resizeEvent(self, _event) -> None:  # type: ignore[override]
        self._place_bubble()
        self._refit_roster()

    def _refit_roster(self) -> None:
        """窄窗口（或展开情报手册）时收起左栏名单：棋盘面积优先于次要面板（《UI 优化方案》§4.1）。
        估算按当前高度下棋盘需要的宽度来：名单收起之后棋盘不该比它本来就有的格子更小。"""
        if self.view is None or self.height() < 200:
            return
        board_height = max(1, self.height() - self.hud.height() - self.log.height() - 34)
        margin = self.board._margin() * 2 + 10
        cell = max(1, (board_height - self.legend.height() - margin) // 9)
        need = cell * 9 + margin
        extras = self.side.width() + (self.handbook.width() if self.handbook.isVisible() else 0)
        room = self.width() - extras - 30
        self.roster.setVisible(room - self.roster.width() >= need)

    def _roster_pick(self, unit_id: int) -> None:
        """左栏名单上点了一行：等同在棋盘上点这只单位。"""
        if self.view is None or unit_of(self.view, unit_id) is None:
            return
        self.selected = unit_id
        self._refresh()

    def _place_bubble(self) -> None:
        if self.pending is not None:
            point = self.board.geometry().center() - self.bubble.rect().center()
            self.bubble.move(max(0, point.x()), max(0, point.y()))

    # ------------------------------------------------------------------ 运行期的选择（CHOOSE）
    def _choice_kind(self) -> Optional[str]:
        """现在有没有等着玩家做的选择：强化三选一（"augment"）或裂隙（"rift"）。"""
        if self.view is None:
            return None
        augment = self.view["augment"]
        if augment is not None and augment["chosen"] is None:
            return "augment"
        pending = self.view["pending"]
        if pending is not None and pending["kind"] != "momentum_move":
            return "rift"
        return None

    def _choice_candidates(self, kind: str) -> List[Dict[str, Any]]:
        if kind == "augment":
            return list(self.view["augment"]["candidates"])
        augments = get_registry().augments
        return [{"id": augment_id, "name": augments[augment_id].name, "desc": augments[augment_id].desc}
                for augment_id in self.view["pending"]["context"]["candidates"]]

    def _open_choice(self) -> None:
        """弹出强化 / 裂隙的选择框，把选中的命令提交上去。"""
        self._choice_open = False
        kind = self._choice_kind()
        if not self.interactive or self.view is None or kind is None:
            return
        title = ("第 %d 轮强化：三选一" % int(self.view["meta"]["round"]) if kind == "augment"
                 else "发现裂隙：选一个强化，或者放弃")
        options = [o for o in self.options if o.action.kind == Kind.CHOOSE]
        option = self.choose(title, self._choice_candidates(kind), options, unit_texts(self.view), self)
        if option is None:
            self.choice_button.setText("做出选择")
            self.choice_button.setVisible(True)       # 选择框没有带回命令：留一个按钮让人重新打开
            return
        self.choice_button.setVisible(False)
        self.interactive = False                      # 提交之后、下一份投影到达之前，不再接受输入
        self._refresh()
        self.submitRequested.emit(option.action)

    def _choice_button(self) -> None:
        if self._choice_kind() is not None:
            self._open_choice()
            return
        skip = momentum_skip(self.options)
        if skip is not None:
            self._ask(skip, None)

    # ------------------------------------------------------------------ 刷新
    def _refresh(self) -> None:
        if self.view is None:
            return
        highlights, paths = {}, []  # type: Dict[int, str], List[List[int]]
        if self.momentum:
            highlights = dict((tile, "move") for tile in self.momentum)
        if self.targeting is not None:
            highlights.update(self.targeting.highlights())
        option = self._hovered_option()
        covered = footprint(option, self.view) if option is not None else []
        if option is not None and self.pending is None:
            highlights = dict((tile, kind) for tile, kind in highlights.items() if tile not in covered)
            highlights.update(dict((tile, "target") for tile in covered))
            line = path_of(option.action)
            unit = unit_of(self.view, option.action.unit_id)
            if line and unit is not None and unit["position"] is not None:
                paths = [[int(unit["position"])] + line]
        self.board.set_highlights(highlights)
        self.board.set_paths(paths)
        self.board.set_selected("own:%d" % self.selected if self.selected is not None else None)
        self.roster.set_selected(self.selected)
        self._show_panels()
        self.unit_panel_show()
        self._apply_debug()
        self._status()

    def _show_panels(self) -> None:
        """顶栏、胜利进度、手牌、行动栏：它们的输入（投影、合法命令、选中的单位、能不能操作）没变就不重画。
        悬停换一格也要刷新高亮与预览，但这些面板的内容并没有变——每次都重画的话鼠标在棋盘上移动会发卡。"""
        inputs = (self.view, self.options, self.selected, self.interactive)
        shown = self._panels
        if shown is not None and shown[0] is self.view and shown[1] is self.options and shown[2:] == inputs[2:]:
            return
        self._panels = inputs
        self.hud.set_view(self.view)
        self.roster.set_view(self.view)             # 胜利进度在左栏名单的底部（由它一并刷新）
        self.hand.set_view(self.view)
        self.handbook.show_view(self.view)
        self.action_bar.set_context(self.view, self.options, self.selected, self.interactive)

    def _hovered_option(self) -> Optional[CommandOption]:
        """悬停的那一格对应的命令（选目标时）。"""
        if self.hover is None:
            return None
        if self.targeting is not None:
            return self.targeting.option_at(self.hover)
        return self.momentum.get(self.hover) if self.momentum else None

    def unit_panel_show(self) -> None:
        """单位面板：悬停的目标预览 > 选中的单位 > 悬停格的情报 > 提示。"""
        if self.view is None:
            return
        option = self._hovered_option()
        if option is not None and self.pending is None:
            lines = describe(option, self.view).split("\n")
            self.unit_panel.show_tile(["悬停预览：" + lines[0]] + lines[1:])
        elif self.selected is not None:
            unit = unit_of(self.view, self.selected)
            if unit is not None:
                self.unit_panel.show_unit(self.view, unit, self.action_bar.usable_skills)
        elif self.hover is not None:
            self.unit_panel.show_tile(self.unit_panel.tile_lines(self.view, self.hover)
                                      + enemy_lines(self.view, self.hover))
        else:
            # 什么都没选、也没悬停：摆出这位玩家自己的强化与链接（选过之后随时能回看它们是做什么的）
            lines = own_powers_lines(self.view)
            if not lines:
                rounds = "、".join(str(number) for number in get_registry().ruleset.augment_rounds)
                lines = ["还没有强化。第 %s 轮开始时各三选一，探索裂隙也能获得。" % rounds]
            self.unit_panel.show_tile(["你的强化与链接"] + lines)

    def _apply_debug(self) -> None:
        if self._debug_spec is None:
            self.board.set_debug({}, [])
        else:
            self.board.set_debug(*debug_overlay(self._debug_spec, self.board.model))

    def _status(self) -> None:
        if self.momentum:
            self.hint.setText("战斗惯性：击倒者可以免费移到相邻一格。点一个高亮格，或者跳过。")
            self.choice_button.setText("跳过免费移动")
            self.choice_button.setVisible(self.interactive)
        elif self.targeting is not None:
            self.hint.setText("选择目标：点高亮的格；悬停看费用与预览。Esc / 右键取消")
        elif self.pending is not None:
            self.hint.setText("确认之后才会执行。Enter 确认 · Esc / 右键取消")
        elif not self.interactive:
            self.hint.setText("")
        else:
            self.hint.setText("点击己方单位下令；悬停看情报")
        self.hud.set_status(self.notice)

    def _presented(self) -> None:
        """动画演完了（或被跳过）。"""
        self.presentationDone.emit()
