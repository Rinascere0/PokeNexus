"""确认气泡（设计 06 §3 第 4 步）：左键选定目标之后弹出——行动、单位、费用、效果摘要。

点"确认"或按 Enter 提交；Esc、右键或"取消"放弃未提交的选择，不影响任何状态。
它不是模态框：出现期间不能改选别的目标（先取消），但棋盘照常显示。
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QPushButton

from .. import theme
from ..panels import label


class ConfirmBubble(QFrame):
    confirmed = pyqtSignal()
    cancelled = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("confirm_bubble")
        self.setProperty("panel", True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet("#confirm_bubble { border: 1px solid %s; }" % theme.ACCENT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        self.text = label("", name="confirm_text", wrap=True)
        self.text.setMinimumWidth(300)
        self.text.setMaximumWidth(480)
        layout.addWidget(self.text)
        self.ok = QPushButton("确认（回车）")
        self.ok.setObjectName("confirm_ok")
        self.ok.setProperty("primary", True)
        self.ok.setFocusPolicy(Qt.NoFocus)
        self.ok.clicked.connect(lambda: self.confirmed.emit())
        self.cancel = QPushButton("取消（Esc）")
        self.cancel.setObjectName("confirm_cancel")
        self.cancel.setFocusPolicy(Qt.NoFocus)
        self.cancel.clicked.connect(lambda: self.cancelled.emit())
        for button in (self.ok, self.cancel):
            layout.addWidget(button, 0, Qt.AlignVCenter)
        self.hide()

    def show_option(self, text: str) -> None:
        self.text.setText(text)
        self.adjustSize()
        self.show()
        self.raise_()
        self.setFocus()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        """一隐藏就清空：气泡里是上一位玩家的行动与剩余 AP，交接之后不能还留在控件里。"""
        self.text.setText("")
        super().hideEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.confirmed.emit()
        elif event.key() == Qt.Key_Escape:
            self.cancelled.emit()
        else:
            event.ignore()
