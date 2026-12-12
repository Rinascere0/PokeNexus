"""部署屏（设计 06 §4）：明确的三步工作流，地形保持公开亮度。

第 1 步：为初始伙伴点选起点；第 2 步：从右侧列表里选潜伏伙伴；第 3 步：点选距起点不超过 2 格的格子；
确认后提交，等对方提交完由引擎自动布局并进入第 1 轮。右键退回上一步。

棋盘上：合法部署格是蓝色角标、选定的起点是金色描边、潜伏伙伴的待放格带绿色角标（伏）——
地形不再罩一整片暗色（《UI 优化方案》§3.2：地形公开且保持正常亮度，只用标记表达"可以点哪里"）。
右侧的六只伙伴按 初始 / 潜伏 / 待系统分配 分组；区域与失散伙伴的位置由引擎随机决定，界面不预览。
"""

from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

from ...core.actions import ActionKind, CommandOption
from ...core.constants import TILE_COUNT, manhattan, tile_name
from .. import theme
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
STEP_CAPTIONS = ("初始伙伴", "潜伏伙伴", "确认部署")
PANEL_WIDTH, STEPS_WIDTH = 344, 208


class StepBox(QFrame):
    """部署流程的一步：序号与标题，外加当前所处的状态（进行中金色、已完成绿色、未到低亮度）。"""

    def __init__(self, index: int, parent=None) -> None:
        super().__init__(parent)
        self.index = index
        self.setObjectName("deploy_step_box_%d" % index)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(1)
        layout.addWidget(label("<b>%02d　%s</b>" % (index + 1, STEP_CAPTIONS[index]), name="deploy_step_%d" % index))
        self.detail = label("", name="deploy_step_detail_%d" % index, muted=True, small=True, wrap=True)
        layout.addWidget(self.detail)
        self.set_state("todo", "")

    def set_state(self, state: str, detail: str) -> None:
        self.detail.setText(detail)
        border = {"active": (theme.ACCENT, theme.RAISED), "done": (theme.GREEN, "transparent"),
                  "todo": (theme.BORDER, "transparent")}[state]
        self.setStyleSheet("#deploy_step_box_%d { border: 1px solid %s; border-radius: 8px; background: %s; }"
                           % (self.index, border[0], border[1]))


class DeployScreen(QWidget):
    submitRequested = pyqtSignal(object)        # GameAction
    presentationDone = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("deploy_screen")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        steps_panel = QWidget()
        steps_panel.setFixedWidth(STEPS_WIDTH)
        steps = QVBoxLayout(steps_panel)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(6)
        self.title = label("部署", name="deploy_title")
        self.title.setProperty("heading", True)
        steps.addWidget(self.title)
        self.step_boxes = [StepBox(index) for index in range(3)]
        for box in self.step_boxes:
            steps.addWidget(box)
        self.step = label("", name="deploy_step", wrap=True)
        steps.addWidget(self.step, 1)
        layout.addWidget(steps_panel)
        self.board = BoardView(assets)
        self.board.tileClicked.connect(self._tile_clicked)
        layout.addWidget(self.board, 1)
        panel = QWidget()
        panel.setFixedWidth(PANEL_WIDTH)
        side = QVBoxLayout(panel)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(5)
        self.roster_title = label("己方六只伙伴", name="deploy_roster_title")
        self.roster_title.setProperty("heading", True)
        side.addWidget(self.roster_title)
        self.initial = label("", name="deploy_initial", wrap=True)
        side.addWidget(self.initial)
        side.addWidget(label("潜伏伙伴（开局休眠，位置只有你知道）", name="deploy_ambush_caption", muted=True, small=True,
                             wrap=True))
        self.units = QListWidget()
        self.units.setObjectName("deploy_units")
        self.units.currentRowChanged.connect(self._unit_picked)
        side.addWidget(self.units, 1)
        self.rest = label("", name="deploy_rest", muted=True, small=True, wrap=True)
        side.addWidget(self.rest)
        self.hint = label("", name="deploy_hint", wrap=True)
        side.addWidget(self.hint)
        self.confirm = QPushButton("确认部署")
        self.confirm.setObjectName("deploy_confirm")
        self.confirm.setProperty("primary", True)
        self.confirm.setEnabled(False)
        self.confirm.clicked.connect(lambda: self.confirm_deploy())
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
        self.initial.setText("")
        self.rest.setText("")
        self.units.clear()
        for box in self.step_boxes:                    # 步骤框里的"起点 / 潜伏伙伴"也是上一位的部署，不能留
            box.set_state("todo", "")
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
        self.initial.setText("初始伙伴　<b>%s</b>" % self._initial_name())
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
            # 轮不到自己落子（已经提交，或者还不到时候）：棋盘照常明亮，等着就行
            candidates = set(range(TILE_COUNT))
            text = "你已提交部署，等对方提交后对局开始。" if info.get("submitted") else "等待部署……"
        elif self.start is None:
            candidates, highlights = set(starts), dict((t, "deploy") for t in starts)
            text = STEP_TEXT[0].format(initial=self._initial_name())
        elif self.unit is None:
            candidates, highlights = set(starts), {self.start: "start"}
            text = STEP_TEXT[1]
        else:
            limit = int(info.get("ambush_max_distance", 2))
            model = self.board.model
            candidates = set(t for t in starts if t != self.start and manhattan(t, self.start) <= limit
                             and model.unit_at(t) is None)
            highlights = dict((t, "deploy") for t in candidates)
            highlights[self.start] = "start"
            text = STEP_TEXT[2].format(limit=limit)
        self.step.setText(text)
        self.board.set_highlights(highlights)
        self.board.set_badges({} if self.tile is None else {int(self.tile): "伏"})
        initial_id = self._info().get("initial_unit_id")
        rest = [u["name"] for u in (self.view or {}).get("own_units", [])
                if u["id"] != initial_id and u["id"] != self.unit]
        self.rest.setText("待系统分配：%s\n区域伙伴 ×2 · 失散伙伴 ×2，由系统随机分配（不预览坐标）"
                          % ("、".join(rest) if rest else "—"))
        self._show_steps(text, info)
        self.hint.setText("起点 %s　·　潜伏伙伴 %s　·　位置 %s" % (
            tile_name(self.start) if self.start is not None else "—",
            self._unit_name() or "—", tile_name(self.tile) if self.tile is not None else "—"))
        ready = None not in (self.start, self.unit, self.tile)
        self.confirm.setEnabled(self.interactive and not info.get("submitted") and ready)

    def _show_steps(self, text: str, info: Dict[str, Any]) -> None:
        """左边三步框的状态：哪一步在进行、哪些已完成；已提交就全部标成完成。"""
        initial = self._initial_name()
        details = (
            "%s · 起点 %s" % (initial or "—", tile_name(self.start) if self.start is not None else "待选"),
            "%s" % (self._unit_name() or "待选"),
            "位置 %s" % (tile_name(self.tile) if self.tile is not None else "待选"),
        )
        if info.get("submitted"):
            states = ("done", "done", "done")
        elif not self.interactive:
            states = ("todo", "todo", "todo")
        else:
            states = ("active", "todo", "todo")
            if self.start is not None:
                states = ("done", "active", "todo")
            if self.unit is not None:
                states = ("done", "done", "active" if self.tile is None else "done")
        for box, state, detail in zip(self.step_boxes, states, details):
            box.set_state(state, detail)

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
