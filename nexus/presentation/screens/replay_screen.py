"""回放屏（设计 07 §3）：在一份**已经校验过**的回放上前进 / 后退，按视角显示。

视角：
- 玩家视角（蓝方 / 红方）：显示那一方**当时自己的投影**——他的手牌、他的情报等级、他看得见的敌人，
  与对局时看到的一字不差（回放服务逐条比对哈希，再按当时的状态重新投影）
- 全知视角：只有回放里的对局已经结束才提供

打开时停在最后一步；可以逐条前进 / 后退、拖动进度条、自动播放。回放是只读的：这里没有任何提交入口。
"""

from typing import Any, Dict, Optional

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QSlider, QVBoxLayout, QWidget

from ..assets import AssetStore
from ..board.board_view import BoardView
from ...core.actions import ActionKind, GameAction
from ...core.constants import tile_name
from ..panels import label
from ..panels.hand_view import HandView
from ..panels.hud import HudBar
from ..panels.log_view import LogView
from ..panels.unit_panel import UnitPanel
from ..battle_text import enemy_lines
from ..view_model import (
    ACTION_NAMES, ROUTE_NAMES, build_board, build_spectator_board, side_name, spectator_tile_lines, unit_of)

SIDES = ("蓝方视角", "红方视角")
OMNISCIENT = "全知（对局已结束）"
PLAY_MS = 700          # 自动播放时每一步停留的时间


def action_text(action: GameAction, spec: Dict[str, Any]) -> str:
    """这一步做了什么（全知视角：单位都写真名）。"""
    kind = action.kind
    if kind == ActionKind.DRAFT_PICK:
        return "选第 %d 张槽卡" % (int(action.payload["slot"]) + 1)
    if kind == ActionKind.DEPLOY:
        payload = action.payload
        return "起点 %s，潜伏伙伴 %s 放在 %s" % (
            tile_name(int(payload["initial_tile"])), _unit_name(spec, int(payload["ambush_unit_id"])),
            tile_name(int(payload["ambush_tile"])))
    parts = [ACTION_NAMES[kind]]
    unit = _unit_name(spec, action.unit_id) if action.unit_id is not None else None
    if unit is not None:
        parts.append(unit)
        skill = next((s["name"] for s in _unit(spec, action.unit_id)["skills"] if s["id"] == action.skill_id), None)
        if skill is not None:
            parts.append("「%s」" % skill)
    if action.target_tile is not None:
        parts.append("→ " + tile_name(int(action.target_tile)))
    if action.kind == ActionKind.DECLARE and action.route:
        parts.append("「%s」" % ROUTE_NAMES.get(action.route, action.route))
    if action.kind == ActionKind.CHOOSE:
        parts.append("(%s)" % ("、".join(action.choice_ids) or "无"))
    return " ".join(parts)


def _unit(spec: Dict[str, Any], unit_id: Optional[int]) -> Dict[str, Any]:
    for unit in spec["units"]:
        if unit_id is not None and int(unit["id"]) == int(unit_id):
            return unit
    return {}


def _unit_name(spec: Dict[str, Any], unit_id: Optional[int]) -> Optional[str]:
    unit = _unit(spec, unit_id) if unit_id is not None else None
    return unit["name"] if unit else None


class ReplayScreen(QWidget):
    menuRequested = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("replay_screen")
        self.player = None
        self._updating = False
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)
        self.hud = HudBar()
        self.hud.settings.hide()                 # 回放里没有设置入口，也没有情报手册
        self.hud.handbook.hide()
        root.addWidget(self.hud)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.menu = QPushButton("主菜单")
        self.menu.setObjectName("replay_menu")
        self.menu.clicked.connect(lambda: self.menuRequested.emit())
        bar.addWidget(self.menu)
        bar.addWidget(label("视角", muted=True))
        self.perspective = QComboBox()
        self.perspective.setObjectName("replay_perspective")
        self.perspective.currentIndexChanged.connect(lambda _index: self.show_step(self.index))
        bar.addWidget(self.perspective)
        self.buttons = {}  # type: Dict[str, QPushButton]
        for name, text in (("replay_first", "|◀"), ("replay_prev", "◀"), ("replay_play", "▶ 播放"),
                           ("replay_next", "▶"), ("replay_last", "▶|")):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setFixedWidth(72)
            bar.addWidget(button)
            self.buttons[name] = button
        self.buttons["replay_first"].clicked.connect(lambda: self.show_step(0))
        self.buttons["replay_prev"].clicked.connect(lambda: self.show_step(max(0, self.index - 1)))
        self.buttons["replay_next"].clicked.connect(lambda: self.show_step(min(self.last, self.index + 1)))
        self.buttons["replay_last"].clicked.connect(lambda: self.show_step(self.last))
        self.buttons["replay_play"].clicked.connect(self.toggle_play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setObjectName("replay_slider")
        self.slider.setPageStep(1)
        self.slider.valueChanged.connect(self._slider_moved)
        bar.addWidget(self.slider, 1)
        self.step_label = label("", name="replay_step")
        self.step_label.setMinimumWidth(330)
        bar.addWidget(self.step_label)
        root.addLayout(bar)
        middle = QHBoxLayout()
        middle.setSpacing(8)
        self.board = BoardView(assets)
        self.board.tileHovered.connect(self._hovered)
        self.board.tileClicked.connect(lambda tile, _button: self._hovered(tile))     # 触屏等没有悬停时的等价操作
        middle.addWidget(self.board, 1)
        side = QWidget()
        side.setFixedWidth(390)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.info = label("", name="replay_info", wrap=True)
        self.info.setProperty("heading", True)
        column.addWidget(self.info)
        self.unit_panel = UnitPanel(assets)
        column.addWidget(self.unit_panel, 1)
        self.hand = HandView()
        column.addWidget(self.hand)
        middle.addWidget(side)
        root.addLayout(middle, 1)
        self.log = LogView()
        self.log.setFixedHeight(120)
        root.addWidget(self.log)
        self.timer = QTimer(self)
        self.timer.setInterval(PLAY_MS)
        self.timer.timeout.connect(self._tick)
        self._source = None  # type: Optional[Dict[str, Any]]       # 当前这一步、当前视角下显示的那份视图

    # ------------------------------------------------------------------ 位置
    @property
    def index(self) -> int:
        return self.player.index if self.player is not None else 0

    @property
    def last(self) -> int:
        return self.player.length - 1 if self.player is not None else 0

    @property
    def omniscient(self) -> bool:
        return self.perspective.currentText() == OMNISCIENT

    def load(self, player, omniscient: bool = False) -> None:
        """打开一份回放。``omniscient``：直接切到全知视角（回放必须已经结束）。"""
        self.clear()
        self.player = player
        self.perspective.blockSignals(True)
        self.perspective.addItems(list(SIDES))
        if player.finished:
            self.perspective.addItem(OMNISCIENT)
        self.perspective.setCurrentIndex(self.perspective.count() - 1 if omniscient and player.finished else 0)
        self.perspective.blockSignals(False)
        self.show_step(player.index)

    def clear(self) -> None:
        self.timer.stop()
        self.buttons["replay_play"].setText("▶ 播放")
        self.player, self._source = None, None
        self.perspective.blockSignals(True)
        self.perspective.clear()
        self.perspective.blockSignals(False)
        self.hud.clear()
        self.hand.clear()
        self.unit_panel.clear()
        self.log.clear()
        self.board.clear()
        self.step_label.setText("")
        self.info.setText("")
        self.slider.setRange(0, 0)

    def show_step(self, index: int) -> None:
        """显示第 index 步（0 = 还没有任何命令）。"""
        player = self.player
        if player is None or not 0 <= index < player.length:
            return
        self._updating = True
        try:
            player.seek(index)
            self.slider.setRange(0, self.last)
            self.slider.setValue(index)
            self._show()
        finally:
            self._updating = False

    def step_forward(self) -> bool:
        """前进一步；已经在最后一步时返回 False。"""
        player = self.player
        if player is None or not player.step_forward():
            return False
        self.show_step(player.index)
        return True

    def toggle_play(self) -> None:
        if self.timer.isActive():
            self.timer.stop()
        elif self.player is not None and self.index < self.last:
            self.timer.start()
        self.buttons["replay_play"].setText("❚❚ 暂停" if self.timer.isActive() else "▶ 播放")

    # ------------------------------------------------------------------ 内部
    def _tick(self) -> None:
        if not self.step_forward():
            self.toggle_play()                    # 播到最后一步：停下来

    def _slider_moved(self, value: int) -> None:
        if not self._updating:
            self.show_step(value)

    def _show(self) -> None:
        player = self.player
        if player is None:
            return
        step = player.steps[self.index]
        spec = player.spectator_view() if self.omniscient else None
        view = None if spec is not None else player.view_for(self.perspective.currentIndex())
        self._source = spec or view
        if spec is not None:
            self.board.set_model(build_spectator_board(spec, player.registry), None)
            self.hud.set_spectator(spec)
            self.hand.set_spectator(spec)
            events = list(player.events_of(0))                  # 双方各自看到的事件，去掉重复的文字
            texts = set(ev.text for ev in events)
            events += [ev for ev in player.events_of(1) if ev.text not in texts]
            what = "" if step.action is None else "%s：%s" % (side_name(step.action.actor_player),
                                                             action_text(step.action, spec))
        elif view is not None:
            self.board.set_model(build_board(view), int(view["meta"]["viewer"]))
            self.hud.set_view(view)
            self.hand.set_view(view)
            events = player.events_of(self.perspective.currentIndex())
            what = "" if step.action is None else "%s 行动" % side_name(step.action.actor_player)
        self.info.setText("第 %d 轮 · %s" % (int(step.state.round), what or "开局（还没有任何命令）"))
        self.step_label.setText("第 %d / %d 步 · %s" % (self.index, self.last, what or "开局"))
        self.log.clear()
        self.log.append(ev.text for ev in events)
        self.unit_panel.show_tile(["", "悬停棋盘查看情报；全知视角下显示的是真实内容。"])

    def _hovered(self, tile: int) -> None:
        """悬停一格：玩家视角只显示那一方当时知道的，全知视角显示真实内容。"""
        source = self._source
        if source is None:
            return
        if self.omniscient:
            self.unit_panel.show_tile(spectator_tile_lines(source, tile))
            return
        unit = unit_of(source, source["tiles"][tile]["own_unit"])
        if unit is not None:
            self.unit_panel.show_unit(source, unit, set())
        else:
            self.unit_panel.show_tile(self.unit_panel.tile_lines(source, tile) + enemy_lines(source, tile))

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        key = event.key()
        if key == Qt.Key_Left:
            self.show_step(max(0, self.index - 1))
        elif key == Qt.Key_Right:
            self.show_step(min(self.last, self.index + 1))
        elif key == Qt.Key_Home:
            self.show_step(0)
        elif key == Qt.Key_End:
            self.show_step(self.last)
        elif key == Qt.Key_Space:
            self.toggle_play()
        else:
            event.ignore()
