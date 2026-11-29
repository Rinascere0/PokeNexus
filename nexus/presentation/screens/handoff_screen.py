"""交接遮罩（设计 06 §4）：盖住整个窗口的不透明层——"请把设备交给 蓝 / 红 方"。

它是热座保密的最后一道可见屏障：遮罩出现时，下面的各屏已经被 ``clear()`` 清空，
控制器也没有观看者。遮罩上只有一句话和一个按钮，不含任何一方的数据。
"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QPushButton, QVBoxLayout, QWidget

from .. import theme
from ..view_model import side_name
from ..panels import label


class HandoffOverlay(QWidget):
    confirmed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("handoff_overlay")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        layout = QVBoxLayout(self)
        layout.addStretch(2)
        self.title = label("", name="handoff_title", wrap=True)
        self.title.setProperty("title", True)
        self.title.setAlignment(Qt.AlignCenter)
        self.note = label("", name="handoff_note", muted=True, wrap=True)
        self.note.setAlignment(Qt.AlignCenter)
        self.button = QPushButton("我准备好了（空格 / 回车）")
        self.button.setObjectName("handoff_confirm")
        self.button.setProperty("primary", True)
        self.button.setFixedWidth(280)
        self.button.clicked.connect(lambda: self.confirmed.emit())
        row = QVBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.button, 0, Qt.AlignHCenter)
        for widget in (self.title, self.note):
            layout.addWidget(widget)
        layout.addSpacing(18)
        layout.addLayout(row)
        layout.addStretch(3)
        self._who = None
        self.hide()                      # 平时不显示；只在等交接时由主窗口 show_handoff

    def show_handoff(self, player, reveal: bool) -> None:
        """``player``：接下来该谁；``reveal``：交接后要向本人揭示刚选中的暗牌。"""
        self._who = player
        self.title.setText("请把设备交给 %s" % side_name(player))
        if reveal:
            self.note.setText("%s 刚选中了一张暗牌。确认之后才会显示选到了什么，而且只给 %s 自己看。"
                              % (side_name(player), side_name(player)))
        else:
            self.note.setText("确认之前不显示任何一方的手牌、情报与暗牌")
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.setFocus()
        self.button.setFocus()

    @property
    def who(self):
        return self._who

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.BG))
        painter.setPen(QColor(theme.BORDER))
        painter.drawRect(self.rect().adjusted(1, 1, -2, -2))

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.confirmed.emit()
            return
        super().keyPressEvent(event)
