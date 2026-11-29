"""日志（设计 06 §2）：只含当前观看者可见的事件，一行一条，最新的在最下面。

日志里可能留着上一位玩家的私密事件（"获得了道具「伤药」"）：交接前必须 ``clear()``。
"""

from typing import Iterable

from PyQt5.QtWidgets import QPlainTextEdit

from .. import theme


class LogView(QPlainTextEdit):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("log_view")
        self.setReadOnly(True)
        self.setMaximumBlockCount(2000)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setMinimumHeight(96)
        self.points = 10
        self.set_font_size(10)

    def set_font_size(self, points: int) -> None:
        """日志的字号（磅）。等宽字体；中文字形由 Qt 自动回退到系统中文字体（混排）。

        用这个控件自己的样式表来设字体，不用 ``setFont``：全局样式表给每一个控件都规定了字体，
        ``setFont`` 设的字体会在控件第一次显示时被它盖掉——那样启动之后日志并不是设置里的字体，
        要打开过一次设置对话框才是。"""
        self.points = max(8, int(points))
        self.setStyleSheet('QPlainTextEdit { font-family: "%s"; font-size: %dpx; }'
                           % (theme.LOG_FONT_FAMILY, self.points + 6))

    def append(self, lines: Iterable[str]) -> None:
        """追加若干行（空行跳过）。"""
        text = "\n".join(line for line in lines if line)
        if text:
            self.appendPlainText(text)
