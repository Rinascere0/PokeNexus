"""部署屏（设计 06 §4）：只让己方半场的可部署格保持明亮，其余格调暗。

第 1 步：为初始伙伴点选起点；第 2 步：从其余五只里选潜伏伙伴；第 3 步：点选距起点不超过 2 格的格子；
确认后提交，等对方提交完由引擎自动布局并进入第 1 轮。右键退回上一步。
"""

from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from ...core.actions import ActionKind, CommandOption
from ...core.constants import TILE_COUNT, manhattan, tile_name
from ..assets import AssetStore
from ..board.board_view import BoardView
from ..panels import label
from ..panels.log_view import LogView
from ..settings import Settings
from ..view_model import ROLE_NAMES, build_board, type_text

MOVEMENT_NAMES = {"land": "陆地", "water_walk": "水行", "fly": "飞行", "phase": "穿墙"}
STEP_TEXT = (
    "第 1 步：在己方靠边的两行里，为初始伙伴「{initial}」点一个起点。\n"
    "离中央遗迹近、周围暗格多的地方更好探索。",
    "第 2 步：从右边列表里选一只潜伏伙伴。\n它开局处于休眠，位置只有你知道。",
    "第 3 步：点一个距起点不超过 {limit} 格的格子放潜伏伙伴，然后点「确认部署」。\n"
    "放在起点旁边，唤醒只要 1 AP。",
)


class DeployScreen(QWidget):
    submitRequested = pyqtSignal(object)        # GameAction
    presentationDone = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("deploy_screen")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.board = BoardView(assets)
        self.board.tileClicked.connect(self._tile_clicked)
        layout.addWidget(self.board, 1)
        panel = QWidget()
        panel.setFixedWidth(370)
        side = QVBoxLayout(panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(6)
        self.title = label("部署", name="deploy_title")
        self.title.setProperty("heading", True)
        self.step = label("", name="deploy_step", wrap=True)
        self.step.setMinimumHeight(64)
        self.units = QListWidget()
        self.units.setObjectName("deploy_units")
        self.units.currentRowChanged.connect(self._unit_picked)
        self.hint = label("", name="deploy_hint", muted=True, wrap=True)
        self.confirm = QPushButton("确认部署")
        self.confirm.setObjectName("deploy_confirm")
        self.confirm.setProperty("primary", True)
        self.confirm.setEnabled(False)
        self.confirm.clicked.connect(lambda: self.confirm_deploy())
        for widget in (self.title, self.step, self.units, self.hint):
            side.addWidget(widget)
        side.addWidget(self.confirm)
        self.log = LogView()
        self.log.setFixedHeight(96)
        side.addWidget(self.log)
        layout.addWidget(panel)
        self.view = None  # type: Optional[Dict[str, Any]]
        self.viewer = None  # type: Optional[int]
        self.options = []  # type: List[CommandOption]
        self.start = None  # type: Optional[int]
        self.unit = None  # type: Optional[int]
        self.tile = None  # type: Optional[int]
        self.interactive = False
        self.clear()

    def clear(self) -> None:
        """交接前：投影、部署选择、日志全部清空（潜伏伙伴放在哪只有本人知道）。"""
        self.view, self.viewer, self.options, self.interactive = None, None, [], False
        self.log.clear()
        self.reset()

    def reset(self) -> None:
        """换一份投影：部署的三步从头来。日志留着——它只属于当前这位观看者。"""
        self.start, self.unit, self.tile = None, None, None
        self.board.clear()
        self.step.setText("")
        self.hint.setText("")
        self.units.clear()
        self.confirm.setEnabled(False)

    def set_view(self, view: Dict[str, Any], options: List[CommandOption], interactive: bool) -> None:
        viewer = int(view["meta"]["viewer"])
        if viewer != self.viewer:
            self.clear()                       # 换了观看者：上一位的日志不能留
        self.viewer, self.view, self.options, self.interactive = viewer, view, list(options), interactive
        self.reset()
        info = view["deploy"]
        if info is None:
            return
        self.board.set_model(build_board(view), viewer)
        for unit in view["own_units"]:
            if unit["id"] == info["initial_unit_id"]:
                continue
            item = QListWidgetItem("%s · %s · %s\nHP %d · ATK %d · ARM %d · MOV %d · %s" % (
                unit["name"], type_text(unit["types"]), ROLE_NAMES.get(unit["role"], unit["role"]),
                unit["hp"], unit["atk"], unit["arm"], unit["mov"], MOVEMENT_NAMES.get(unit["movement"], "")))
            item.setData(Qt.UserRole, int(unit["id"]))
            item.setToolTip(item.text())
            self.units.addItem(item)
        self._refresh()

    # ------------------------------------------------------------------ 状态
    def _info(self) -> Dict[str, Any]:
        return (self.view or {}).get("deploy") or {}

    def _starts(self) -> List[int]:
        return [int(t) for t in self._info().get("start_tiles", [])]

    def _initial_name(self) -> str:
        initial = self._info().get("initial_unit_id")
        return next((u["name"] for u in (self.view or {}).get("own_units", []) if u["id"] == initial), "")

    def _unit_name(self) -> str:
        return next((u["name"] for u in (self.view or {}).get("own_units", []) if u["id"] == self.unit), "")

    def _refresh(self) -> None:
        info = self._info()
        starts = self._starts()
        candidates = set()  # type: set
        highlights = {}  # type: Dict[int, str]
        text = ""
        if info.get("submitted") or not self.interactive:
            # 轮不到自己落子（已经提交，或者还不到时候）：没有什么要突出的，棋盘照常明亮
            candidates = set(range(TILE_COUNT))
            text = "你已提交部署，等对方提交后对局开始。" if info.get("submitted") else "等待部署……"
        elif self.start is None:
            candidates, highlights = set(starts), dict((t, "deploy") for t in starts)
            text = STEP_TEXT[0].format(initial=self._initial_name())
        elif self.unit is None:
            candidates, highlights = set(starts), {self.start: "target"}
            text = STEP_TEXT[1]
        else:
            limit = int(info.get("ambush_max_distance", 2))
            model = self.board.model
            candidates = set(t for t in starts if t != self.start and manhattan(t, self.start) <= limit
                             and model.unit_at(t) is None)
            highlights = dict((t, "deploy") for t in candidates)
            highlights[self.start] = "target"
            text = STEP_TEXT[2].format(limit=limit)
        self.step.setText(text)
        self.board.set_highlights(highlights)
        # 只让可以落子的格保持明亮（地形本来就是公开信息，调暗只是为了突出可部署格）
        self.board.set_dimmed(set(range(TILE_COUNT)) - candidates - set(highlights))
        self.hint.setText("起点 %s　·　潜伏伙伴 %s　·　位置 %s" % (
            tile_name(self.start) if self.start is not None else "—",
            self._unit_name() or "—", tile_name(self.tile) if self.tile is not None else "—"))
        ready = None not in (self.start, self.unit, self.tile)
        self.confirm.setEnabled(self.interactive and not info.get("submitted") and ready)

    # ------------------------------------------------------------------ 交互
    def _tile_clicked(self, tile: int, button: int) -> None:
        if not self.interactive or self._info().get("submitted") or self.view is None:
            return
        if button == Qt.RightButton:                      # 右键：退回上一步
            if self.tile is not None:
                self.tile = None
            elif self.unit is not None:
                self.unit = None
                self.units.setCurrentRow(-1)
            else:
                self.start = None
            self._refresh()
            return
        starts = self._starts()
        if self.start is None:
            if tile in starts:
                self.start = tile
                self._refresh()
        elif self.unit is not None and tile != self.start and tile in starts \
                and manhattan(tile, self.start) <= int(self._info()["ambush_max_distance"]):
            self.tile = tile
            self._refresh()

    def _unit_picked(self, row: int) -> None:
        if row < 0 or self.view is None or not self.interactive:
            return
        item = self.units.item(row)
        if item is not None:
            self.unit = int(item.data(Qt.UserRole))
            self._refresh()

    def confirm_deploy(self) -> None:
        for option in self.options:
            payload = option.action.payload
            if option.action.kind == ActionKind.DEPLOY and (int(payload["initial_tile"]), int(payload["ambush_unit_id"]),
                                                            int(payload["ambush_tile"])) == (self.start, self.unit, self.tile):
                self.interactive = False
                self.submitRequested.emit(option.action)
                return

    def apply_settings(self, settings: Settings) -> None:
        self.log.set_font_size(settings.log_font_size)

    def present(self, events, _reveal: Optional[Dict[str, Any]]) -> None:
        self.log.append(ev.text for ev in events)
        self.presentationDone.emit()
