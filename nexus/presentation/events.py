"""给控件直接送鼠标 / 键盘事件（界面测试与截图工具用）。

不用 ``QTest.mouseClick``：它会移动系统的鼠标指针。这里的事件只交给目标控件，不碰桌面，
窗口显示不显示在屏幕上都能用。
"""

from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QKeyEvent, QMouseEvent
from PyQt5.QtWidgets import QApplication, QWidget


def center(rect) -> QPoint:
    """QRectF 的中心取整成 QPoint（鼠标事件用）。"""
    return QPoint(int(rect.center().x()), int(rect.center().y()))


def mouse(widget: QWidget, kind: QEvent, position, button=Qt.LeftButton) -> None:
    """把一个鼠标事件直接交给控件：按下时 button 在 pressed 状态里，抬起 / 移动时不在。"""
    pressed = kind == QEvent.MouseButtonPress
    if kind == QEvent.MouseMove:
        button, pressed = Qt.NoButton, False
    local = QPointF(position)
    global_pos = QPointF(widget.mapToGlobal(position))
    event = QMouseEvent(kind, local, global_pos, global_pos, button,
                        button if pressed else Qt.NoButton, Qt.NoModifier)
    QApplication.sendEvent(widget, event)


def click(widget: QWidget, position, button=Qt.LeftButton) -> None:
    mouse(widget, QEvent.MouseMove, position, button)
    mouse(widget, QEvent.MouseButtonPress, position, button)
    mouse(widget, QEvent.MouseButtonRelease, position, button)


def hover(widget: QWidget, position) -> None:
    mouse(widget, QEvent.MouseMove, position)


def key(widget: QWidget, code) -> None:
    """按下并松开一个键（不按修饰键）。"""
    for kind in (QEvent.KeyPress, QEvent.KeyRelease):
        QApplication.sendEvent(widget, QKeyEvent(kind, code, Qt.NoModifier))
