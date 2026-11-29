"""运行期的选择对话框（设计 06 §3 第 4 步）：强化三选一、裂隙强化，以及"从几项里选一项"。

- 候选与可指定的单位全部来自引擎给出的合法命令：每个候选一行（名称 + 说明），需要指定单位的强化
  （孤高王者 1 只、最终共鸣 2 只）在下面列出可指定的单位，勾够数量才能点"选择"
- 裂隙可以放弃；第 2 / 5 / 8 轮的三选一必须选一个——这种情况下 Esc 与关窗都不起作用，
  对话框一定会带回一条命令
"""

from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QCheckBox, QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from ...core.actions import CommandOption
from ..panels import label
from .dialogs import PickDialog, run_modal

SKIP = "skip"
UNIT_PREFIX = "unit:"
TIER_NAMES = {"normal": "普通", "advanced": "高级", "final": "终局"}


def units_of(option: CommandOption) -> List[int]:
    """一条强化命令指定的单位 ID（升序）。"""
    return sorted(int(ref[len(UNIT_PREFIX):]) for ref in option.action.choice_ids[1:] if ref.startswith(UNIT_PREFIX))


def is_skip(option: CommandOption) -> bool:
    return list(option.action.choice_ids) == [SKIP]


class CandidateRow(QFrame):
    """选择框里的一个候选：名称 + 等级 + 说明（自动换行）。点一下选中，再点一下（或双击）确定。"""

    clicked = pyqtSignal(int)

    def __init__(self, index: int, candidate: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.index = index
        self.setObjectName("augment_candidate_%d" % index)
        self.setProperty("panel", True)
        self.setCursor(Qt.PointingHandCursor)
        self.selected = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(2)
        tier = TIER_NAMES.get(str(candidate.get("tier", "")), "")
        tier_text = "　<span style='color:#9fb0cc'>%s</span>" % tier if tier else ""
        layout.addWidget(label("<b>%s</b>%s" % (candidate["name"], tier_text),
                               name="augment_candidate_name_%d" % index, wrap=True))
        if candidate.get("desc"):
            layout.addWidget(label(str(candidate["desc"]), muted=True, wrap=True))

    def select(self, selected: bool) -> None:
        self.selected = selected
        self.setStyleSheet("#%s { border: 2px solid #f0c453; }" % self.objectName() if selected else "")

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit(self.index)


class AugmentDialog(QDialog):
    def __init__(self, title: str, candidates: List[Dict[str, Any]], options: List[CommandOption],
                 unit_texts: Dict[int, str], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("augment_dialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(560)
        self.unit_texts = dict(unit_texts)
        self.candidates = list(candidates)
        self._by_augment = {}  # type: Dict[str, List[CommandOption]]
        for option in options:
            if not is_skip(option):
                self._by_augment.setdefault(str(option.action.choice_ids[0]), []).append(option)
        self._skip = next((o for o in options if is_skip(o)), None)
        self.chosen = None  # type: Optional[CommandOption]     # 关闭窗口时选定的命令
        self._checks = []  # type: List[QCheckBox]
        self._current = -1
        layout = QVBoxLayout(self)
        layout.addWidget(label(title, name="augment_prompt", wrap=True))
        self.rows = []  # type: List[CandidateRow]
        for index, candidate in enumerate(self.candidates):
            row = CandidateRow(index, candidate)
            row.clicked.connect(self._row_clicked)
            layout.addWidget(row)
            self.rows.append(row)
        self.note = label("", name="augment_note", muted=True, wrap=True)
        layout.addWidget(self.note)
        self.units_box = QVBoxLayout()
        self.units_box.setSpacing(2)
        layout.addLayout(self.units_box)
        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        if self._skip is not None:
            skip = QPushButton("放弃")
            skip.setObjectName("augment_skip")
            skip.clicked.connect(self.reject)
            buttons.addWidget(skip)
        ok = QPushButton("选择")
        ok.setObjectName("augment_ok")
        ok.setProperty("primary", True)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        layout.addLayout(buttons)
        self.select_row(0)

    # ------------------------------------------------------------------ 查询
    def candidate(self) -> Optional[Dict[str, Any]]:
        return self.candidates[self._current] if 0 <= self._current < len(self.candidates) else None

    def checked(self) -> List[int]:
        return sorted(int(check.objectName()[len("augment_unit_"):]) for check in self._checks if check.isChecked())

    def selected(self) -> Optional[CommandOption]:
        """当前选择对应的合法命令：候选 + 勾选的单位。还没勾够时为 None。"""
        candidate = self.candidate()
        if candidate is None:
            return None
        picked = self.checked()
        for option in self._by_augment.get(str(candidate["id"]), []):
            if units_of(option) == picked:
                return option
        return None

    # ------------------------------------------------------------------ 内部
    def _group(self) -> List[CommandOption]:
        candidate = self.candidate()
        return self._by_augment.get(str(candidate["id"]), []) if candidate is not None else []

    def select_row(self, index: int) -> None:
        """选中第 index 个候选，并列出它可指定的单位。"""
        self._current = index
        for row in self.rows:
            row.select(row.index == index)
        for check in self._checks:
            self.units_box.removeWidget(check)
            check.hide()
            check.setParent(None)
            check.deleteLater()
        self._checks = []
        group = self._group()
        need = len(units_of(group[0])) if group else 0
        if need:
            self.note.setText("「%s」需要指定 %d 只单位：在下面勾选" % (self.candidate()["name"], need))
        else:
            self.note.setText("选择后立即生效" if group else "这个强化现在没有可以指定的对象")
        for unit_id in sorted(set(unit_id for option in group for unit_id in units_of(option))):
            check = QCheckBox(self.unit_texts.get(unit_id, "单位 %d" % unit_id))
            check.setObjectName("augment_unit_%d" % unit_id)
            check.toggled.connect(lambda _on=False: self._limit(need))
            self.units_box.addWidget(check)
            self._checks.append(check)

    def _row_clicked(self, index: int) -> None:
        if index == self._current:
            self.accept()                            # 再点一次已经选中的候选 = 确定
        else:
            self.select_row(index)

    def _limit(self, need: int) -> None:
        """最多勾 need 只：勾满之后其余的变灰。"""
        full = len(self.checked()) >= need
        for check in self._checks:
            check.setEnabled(check.isChecked() or not full)

    def accept(self) -> None:  # type: ignore[override]
        option = self.selected()
        if option is None:
            return                                      # 还没勾够单位：不关窗口
        self.chosen = option
        super().accept()

    def reject(self) -> None:  # type: ignore[override]
        """Esc 与关窗都走这里：能放弃的（裂隙）当作"放弃"，必须选的不给关。"""
        if self._skip is None:
            return
        self.chosen = self._skip
        super().reject()

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        key = event.key()
        if key in (Qt.Key_Up, Qt.Key_Down) and self.rows:      # 上下键换候选（回车仍是确定、Esc 仍是取消 / 放弃）
            step = -1 if key == Qt.Key_Up else 1
            self.select_row((self._current + step) % len(self.rows))
        else:
            super().keyPressEvent(event)


def choose_augment(title: str, candidates: List[Dict[str, Any]], options: List[CommandOption],
                   unit_texts: Dict[int, str], parent=None) -> Optional[CommandOption]:
    """弹出强化 / 裂隙的选择框，返回选定的命令。关窗（只在可以放弃时可能）返回 None。"""
    dialog = AugmentDialog(title, candidates, options, unit_texts, parent)
    run_modal(dialog)
    return dialog.chosen


def pick_option(title: str, lines: List[str], name: str, parent=None) -> Optional[int]:
    """从几项里选一项：返回序号，取消返回 None。"""
    dialog = PickDialog(title, lines, name, parent)
    run_modal(dialog)
    return dialog.chosen()
