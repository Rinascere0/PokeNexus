"""对话框：新对局、存档 / 回放列表、设置，以及一个通用的"从几项里选一个"。"""

import random
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QRadioButton,
                             QSlider, QSpinBox, QVBoxLayout)

from ...app import replay_service, save_service
from ..panels import label
from ..settings import Settings

INTERCEPT_HELP = ("防御支援通用能力：护甲 ≥ 1 的激活单位可自动替相邻友军拦截投射攻击（规则书 §8）。"
                  "这是玩家规则设置，开局后不再更改，随存档与回放保存")
SCENARIOS = (("不用", 0), ("从第 3 轮开始", 3), ("从第 6 轮开始", 6), ("从第 9 轮开始", 9))


def _finish(dialog: QDialog, layout: QVBoxLayout, accept: str) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(accept)
    buttons.button(QDialogButtonBox.Cancel).setText("取消")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return buttons


def run_modal(dialog: QDialog) -> int:
    """运行一个模态对话框（``exec_``），关掉后立刻把它从控件树里摘掉并销毁，返回 ``exec_`` 的结果。

    用过的对话框里是某一位玩家的私有信息（强化的候选、手牌、单位状态……）。只 ``hide()`` 的话它会作为
    窗口的子对象留在控件树里——交接之后上一位玩家的这些内容就还藏在窗口里，所以必须销毁。"""
    try:
        return dialog.exec_()
    finally:
        dialog.setParent(None)
        dialog.deleteLater()


class NewGameDialog(QDialog):
    """模式（本地双人 / 人机 / 观战）、AI 执哪一方、难度、双方的自动拦截设置；
    开发菜单（默认关闭）里另有固定 seed 与测试场景。"""

    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("new_game_dialog")
        self.setWindowTitle("新对局")
        self.setModal(True)
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        self.hotseat = QRadioButton("本地双人（热座：每次换人都要交接）")
        self.versus = QRadioButton("人机对局")
        self.watch = QRadioButton("观战：AI 对 AI")
        self.hotseat.setObjectName("mode_hotseat")
        self.versus.setObjectName("mode_versus")
        self.watch.setObjectName("mode_watch")
        self.versus.setChecked(True)
        for widget in (self.hotseat, self.versus, self.watch):
            layout.addWidget(widget)
        layout.addWidget(label("人机对局时 AI 执哪一方", muted=True))
        self.ai_side = QComboBox()
        self.ai_side.setObjectName("ai_side")
        self.ai_side.addItems(["AI 执红方（我执蓝方）", "AI 执蓝方（我执红方）"])
        layout.addWidget(self.ai_side)
        layout.addWidget(label("难度：基础（规则 AI）", name="difficulty", muted=True))
        layout.addWidget(label("观战时坐在哪一方的位置上看：看到的仍是那一方自己的投影（他的手牌与情报），不是全知",
                               muted=True, wrap=True))
        self.audience = QComboBox()
        self.audience.setObjectName("audience")
        self.audience.addItems(["蓝方的位置", "红方的位置"])
        layout.addWidget(self.audience)
        self.intercept_blue = QCheckBox("蓝方：自动拦截")
        self.intercept_red = QCheckBox("红方：自动拦截")
        self.intercept_blue.setObjectName("intercept_blue")
        self.intercept_red.setObjectName("intercept_red")
        for widget, checked in ((self.intercept_blue, settings.intercept_default[0]),
                                (self.intercept_red, settings.intercept_default[1])):
            widget.setChecked(bool(checked))
            widget.setToolTip(INTERCEPT_HELP)
            layout.addWidget(widget)
        self.seed_label = label("固定 seed（-1 = 随机）", muted=True)
        self.seed = QSpinBox()
        self.seed.setObjectName("seed")
        self.seed.setRange(-1, 10 ** 9)
        self.seed.setValue(-1)
        self.seed.setSpecialValueText("随机")
        self.scenario_label = label("测试场景：先让 AI 双方下到某一轮，再按上面选的模式接着下", muted=True, wrap=True)
        self.scenario = QComboBox()
        self.scenario.setObjectName("scenario")
        for text, round_number in SCENARIOS:
            self.scenario.addItem(text, round_number)
        for widget in (self.seed_label, self.seed, self.scenario_label, self.scenario):
            layout.addWidget(widget)
        _finish(self, layout, "开始")
        self.developer_mode = False
        self.show_developer(settings.developer_menu)

    def show_developer(self, visible: bool) -> None:
        """开发菜单（默认关闭）里的两项：固定 seed、测试场景。开没开要自己记着：对话框关掉之后
        再去问控件"可见吗"，答案一律是"不可见"，开发模式的设置就会被悄悄丢掉。"""
        self.developer_mode = bool(visible)
        for widget in (self.seed_label, self.seed, self.scenario_label, self.scenario):
            widget.setVisible(visible)

    def setup(self) -> Dict[str, Any]:
        """开局设置：``ai_players``（AI 执哪几方）、``intercept``（双方的自动拦截）、``seed``；
        观战模式另有 ``audience``（坐在哪一方的位置上看）；开发模式另有 ``scenario``（测试场景的起始轮）。"""
        if self.hotseat.isChecked():
            players = []
        elif self.watch.isChecked():
            players = [0, 1]
        else:
            players = [1] if self.ai_side.currentIndex() == 0 else [0]
        developer = self.developer_mode
        seed = self.seed.value() if developer and self.seed.value() >= 0 else random.randint(1, 10 ** 9)
        return {"ai_players": players,
                "intercept": [self.intercept_blue.isChecked(), self.intercept_red.isChecked()], "seed": seed,
                "audience": self.audience.currentIndex() if players == [0, 1] else None,
                "scenario": int(self.scenario.currentData()) if developer else 0}


class LoadSaveDialog(QDialog):
    """存档（``kind="save"``）或回放（``kind="replay"``）的列表，新的在前。

    列表里不显示文件名：存档与回放的文件名带着 seed，而正式对局里 seed 要到结局才公开。
    """

    def __init__(self, directory, parent=None, kind: str = "save") -> None:
        super().__init__(parent)
        self.kind = kind
        replay = kind == "replay"
        self.setObjectName("load_dialog")
        self.setWindowTitle("打开回放" if replay else "继续对局")
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.addWidget(label("选择一份回放（新的在前）。打开时会逐步重放并核对每一步的哈希。" if replay else (
            "选择一份存档（新的在前）。存档包含双方的完整状态（含隐藏信息），在本机明文保存，不是防作弊机制。"),
            muted=True, wrap=True))
        self.listing = QListWidget()
        self.listing.setObjectName("save_list")
        layout.addWidget(self.listing)
        self._entries = []  # type: List[Dict[str, Any]]
        entries = replay_service.list_replays(directory) if replay else save_service.list_saves(directory)
        for entry in entries:
            self._entries.append(entry)
            self.listing.addItem(QListWidgetItem(self._describe(entry)))
        self.listing.setCurrentRow(0)
        self.buttons = _finish(self, layout, "打开" if replay else "载入")
        self.listing.currentRowChanged.connect(lambda _row: self._refresh())
        self.listing.itemDoubleClicked.connect(self._double_clicked)
        self._refresh()

    def _describe(self, entry: Dict[str, Any]) -> str:
        if "error" in entry:
            return "%s  ——  无法读取：%s" % (entry["name"], entry["error"])
        when = entry["saved_at"] or entry["name"]
        if self.kind == "replay":
            return "%s  seed %s  %d 步%s" % (when, entry["seed"], entry["steps"],
                                           "（对局已结束）" if entry["finished"] else "（对局未结束）")
        agents = entry["settings"].get("ai_players") or []
        mode = "观战" if len(agents) > 1 else "人机" if agents else "热座"
        return "%s  第 %s 轮  %s%s" % (when, entry["round"], mode,
                                     "（对局已结束）" if entry["phase"] == "FINISHED" else "")

    def _double_clicked(self, _item=None) -> None:
        if self.chosen():
            self.accept()

    def chosen(self) -> Optional[str]:
        """选中的文件路径；选到坏文件或列表为空时为 None。"""
        row = self.listing.currentRow()
        if not 0 <= row < len(self._entries) or "error" in self._entries[row]:
            return None
        return str(self._entries[row]["path"])

    def _refresh(self) -> None:
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.chosen() is not None)


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("settings_dialog")
        self.setWindowTitle("设置")
        self.setModal(True)
        self.settings = settings
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        self.animations = QCheckBox("播放动画")
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(5, 30)
        self.speed.setTickInterval(1)
        self.speed.setTickPosition(QSlider.TicksBelow)
        self.speed.setMinimumWidth(220)
        self.fast_handoff = QCheckBox("快速交接（热座：只出遮罩，不向另一位重放事件）")
        self.coordinates = QCheckBox("显示棋盘坐标")
        self.log_size = QSpinBox()
        self.log_size.setRange(8, 16)
        self.developer = QCheckBox("开发菜单（固定 seed、测试场景、导出回放、全图调试）——正式对战请保持关闭")
        self.intercept_blue = QCheckBox("新对局默认：蓝方自动拦截")
        self.intercept_red = QCheckBox("新对局默认：红方自动拦截")
        # 依次排列的控件；(objectName 后缀, 控件)。后缀为 None 的是说明文字
        rows = (("animations", self.animations), (None, label("动画速度（倍）", muted=True)),
                ("speed", self.speed), ("fast_handoff", self.fast_handoff),
                ("coordinates", self.coordinates), (None, label("日志字号（磅）", muted=True)),
                ("log_size", self.log_size), ("developer", self.developer),
                (None, label("新对局默认的自动拦截（规则书 §8 的玩家规则设置）", muted=True, wrap=True)),
                ("intercept_blue", self.intercept_blue), ("intercept_red", self.intercept_red))
        for suffix, widget in rows:
            if suffix:
                widget.setObjectName("setting_%s" % suffix)
            layout.addWidget(widget)
        for widget in (self.intercept_blue, self.intercept_red):
            widget.setToolTip(INTERCEPT_HELP)
        _finish(self, layout, "确定")
        self.load_from(settings)
        self.animations.toggled.connect(self.speed.setEnabled)

    def load_from(self, settings: Settings) -> None:
        self.animations.setChecked(settings.animations)
        self.speed.setValue(int(round(settings.animation_speed * 10)))
        self.speed.setEnabled(settings.animations)
        self.fast_handoff.setChecked(settings.fast_handoff)
        self.coordinates.setChecked(settings.show_coordinates)
        self.log_size.setValue(settings.log_font_size)
        self.developer.setChecked(settings.developer_menu)
        self.intercept_blue.setChecked(bool(settings.intercept_default[0]))
        self.intercept_red.setChecked(bool(settings.intercept_default[1]))

    def accept(self) -> None:  # type: ignore[override]
        settings = self.settings
        settings.animations = self.animations.isChecked()
        settings.animation_speed = self.speed.value() / 10.0
        settings.fast_handoff = self.fast_handoff.isChecked()
        settings.show_coordinates = self.coordinates.isChecked()
        settings.log_font_size = self.log_size.value()
        settings.developer_menu = self.developer.isChecked()
        settings.intercept_default = [self.intercept_blue.isChecked(), self.intercept_red.isChecked()]
        try:
            settings.save()
        except OSError:
            pass                                    # 设置存不下来不算错：这一局照常用
        super().accept()


class PickDialog(QDialog):
    """从几项文字里选一项。``chosen()`` 返回选中的序号。"""

    def __init__(self, title: str, lines: List[str], name: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setWindowTitle(title)
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.addWidget(label(title, wrap=True))
        self.listing = QListWidget()
        self.listing.setObjectName("pick_list")
        self.listing.addItems(lines)
        self.listing.setCurrentRow(0)
        layout.addWidget(self.listing)
        _finish(self, layout, "确定")
        self.listing.itemDoubleClicked.connect(lambda _item: self.accept())

    def chosen(self) -> Optional[int]:
        row = self.listing.currentRow()
        return row if row >= 0 else None
