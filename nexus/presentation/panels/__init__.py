"""对局屏的各个面板。这里放它们共用的小工具：带标题的面板基类、带样式的文字标签、滚动区。"""

from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtWidgets import QApplication, QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget


class PanelBase(QFrame):
    """带边框底色的面板：顶部一个加粗的标题，下面的控件往 ``self.body``（QVBoxLayout）里放。

    ``stretch=False``：不在底部留伸缩空白，多出来的高度都给 ``self.body``——内容可能很长、
    要放在滚动区里的面板（行动栏、手牌）用。
    """

    def __init__(self, title: str, name: str, parent=None, stretch: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setProperty("panel", True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(4)
        heading = QLabel(title)
        heading.setProperty("heading", True)
        outer.addWidget(heading)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(4)
        outer.addLayout(self.body, 0 if stretch else 1)
        if stretch:
            outer.addStretch(1)


class Scroller(QScrollArea):
    """面板内容用的滚动区：没有边框底色，内容可以比面板高。里面的控件往 ``self.box`` 里放。

    往 ``box`` 里加了控件之后要调 ``refit()``：QScrollArea 不会自己发现内容长高了，
    不通知它的话，新加的按钮会被硬塞进视口那么高的内容里，挤成一团。
    """

    def __init__(self, name: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(name)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        inner.setObjectName(name + "_inner")
        inner.setStyleSheet("#%s { background: transparent; }" % inner.objectName())
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 4, 0)
        self.box.setSpacing(3)
        self.setWidget(inner)
        inner.installEventFilter(self)
        self._pending = QTimer(self)
        self._pending.setSingleShot(True)
        self._pending.timeout.connect(self._refit_now)
        # Qt 给一个滚动区的默认最小高度有六七十像素，哪怕里面是空的。窗口矮的时候这点高度要让给面板里的其他东西
        # （对局屏的右栏在 1280×720、125% 缩放下就差这二十来像素）；面板自己至少多高由面板的最小高度管
        self.setMinimumHeight(40)

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self.widget() and event.type() == QEvent.LayoutRequest:
            self.refit()                # 内容的布局变了：滚动区自己不会知道，要把这件事转告它
        return super().eventFilter(watched, event)

    def refit(self) -> None:
        """内容变了：让滚动区重新量一遍内容——内容比视口高时出滚动条，不再把控件硬塞进视口的高度里。

        推迟到下一轮事件循环再做：内容刚变的那一刻（尤其是整屏第一次显示时）布局还在连环更新，
        这时量出来的最小高度偏小，照它去排会把按钮压成一条线。多次调用合并成一次。"""
        self._pending.start()

    def _refit_now(self) -> None:
        QApplication.sendEvent(self, QEvent(QEvent.LayoutRequest))
        self._sync_content()

    def _sync_content(self) -> None:
        """滚动区重新量过之后，内容的布局必须与内容控件的尺寸一致。

        滚动区按"高度随宽度变化"的规则（自动换行的文字）重新量内容时，会直接改内容控件的尺寸。控件还没显示出来时，
        这样的改动不发 Resize 事件，内容的布局就停在旧的尺寸上：控件变高了而布局没跟上，里面的东西会被压扁、
        互相重叠（结算屏的四张表在本机 125% 缩放下就是这样叠到一起的）。"""
        inner = self.widget()
        if inner is None or not inner.isVisible():
            return
        layout = inner.layout()
        if layout is None or layout.geometry() == inner.rect():
            return
        if not layout.activate():                # 已经是激活状态：按控件现在的尺寸重排一遍
            layout.setGeometry(inner.rect())


def label(text: str = "", name: str = "", muted: bool = False, wrap: bool = False, small: bool = False,
          bold: bool = False) -> QLabel:
    """一行文字。``muted``：次要信息的灰色；``wrap``：自动换行；``small``：小一号（9pt）；``bold``：加粗。
    文字可以用鼠标选中复制。

    字号与粗细都走样式表（``QLabel[small="true"]``……），不在这里 ``setFont``：全局样式表给每一个控件都规定了字体，
    控件第一次显示时它会把 ``setFont`` 设的字体盖掉。"""
    result = QLabel(text)
    result.setObjectName(name)
    result.setProperty("muted", muted)
    result.setProperty("small", small)
    result.setProperty("bold", bold)
    result.setWordWrap(wrap)
    result.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return result
