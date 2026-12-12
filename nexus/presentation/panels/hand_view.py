"""手牌区（设计 06 §2）：手牌（只有当前观看者自己的）、碎片、牌库与弃牌堆。

手牌排成横排的卡（《UI 优化方案》§4.3）：第一行名字、第二行费用与种类，悬停看完整说明；
放不下时横向滚动，不换行压高度。手牌是私有信息：交接前必须 ``clear()``。
"""

from typing import Any, Dict, List

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QPushButton, QScrollArea, QWidget

from .. import theme
from ..view_model import card_text, get_registry, side_name
from . import PanelBase, label

CARD_WIDTH, CARD_HEIGHT = 104, 78


class HandView(PanelBase):
    cardClicked = pyqtSignal(int)        # 卡实例 ID：点一张 = 想用它

    def __init__(self, parent=None) -> None:
        super().__init__("手牌", "hand_view", parent, stretch=False)
        self.setMinimumHeight(118)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.resources = label("", name="hand_resources", muted=True, small=True, wrap=True)
        head.addStretch(1)
        head.addWidget(self.resources, 1)
        self.body.addLayout(head, 0)
        self.scroller = QScrollArea()
        self.scroller.setObjectName("hand_scroll")
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QScrollArea.NoFrame)
        self.scroller.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroller.setStyleSheet("QScrollArea { background: transparent; }"
                                    " QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        self.cards_box = QHBoxLayout(inner)
        self.cards_box.setContentsMargins(0, 0, 4, 0)
        self.cards_box.setSpacing(6)
        self.cards_box.addStretch(1)
        self.scroller.setWidget(inner)
        self.body.addWidget(self.scroller, 1)
        self._buttons = []  # type: List[QPushButton]
        self.clear()

    def clear(self) -> None:
        self._drop()
        self.resources.setText("")

    def _drop(self) -> None:
        """把手牌按钮从窗口的控件树里摘掉再销毁：之后 ``findChild`` 找不到带旧手牌文字的按钮。"""
        for button in self._buttons:
            self.cards_box.removeWidget(button)
            button.hide()
            button.setParent(None)
            button.deleteLater()
        self._buttons = []

    def _card_button(self, instance: int, text: str, tip: str, enabled: bool = True) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("card_%d" % instance)
        button.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        button.setEnabled(enabled)
        button.setToolTip(tip)
        button.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
        button.setStyleSheet("QPushButton { background: %s; border: 1px solid %s; border-radius: 8px;"
                             " padding: 4px 6px; text-align: center; }"
                             " QPushButton:hover { border-color: %s; background: %s; }"
                             % (theme.PANEL_ALT, theme.BORDER, "#5a7396", theme.RAISED))
        return button

    def set_view(self, view: Dict[str, Any]) -> None:
        self._drop()
        you, cards = view["you"], view["cards"]
        for card in you["hand"]:
            button = self._card_button(int(card["instance"]), "%s\n%d AP" % (card["name"], int(card["ap"])),
                                       card_text(card))
            button.clicked.connect(lambda _checked=False, instance=card["instance"]: self.cardClicked.emit(instance))
            self.cards_box.insertWidget(self.cards_box.count() - 1, button)
            self._buttons.append(button)
        rules = get_registry()
        names = [rules.cards[card_id].name if card_id in rules.cards else card_id for card_id in cards["discard"][:8]]
        self.resources.setText("手牌 %d/%d · 碎片 ×%d · 牌库 %d · 弃牌 %d%s" % (
            len(you["hand"]), int(view["meta"]["hand_limit"]), you["fragments"], cards["deck_count"],
            len(cards["discard"]), ("\n弃牌堆：" + "、".join(names)) if names else ""))

    def buttons(self) -> List[QPushButton]:
        """手牌区里现在的牌面按钮。"""
        return list(self._buttons)

    def set_spectator(self, spec: Dict[str, Any]) -> None:
        """全知视角（全知回放）：双方的手牌都列出来，标明是谁的。这里只看不点。"""
        self._drop()
        for player in spec["players"]:
            for card in player["hand"]:
                button = self._card_button(int(card["instance"]),
                                           "%s · %s\n%d AP" % (side_name(player["id"]), card["name"], int(card["ap"])),
                                           card_text(card), enabled=False)
                button.setObjectName("spec_card_%d" % card["instance"])
                self.cards_box.insertWidget(self.cards_box.count() - 1, button)
                self._buttons.append(button)
        self.resources.setText("牌库 %d · 弃牌 %d" % (len(spec["cards"]["deck"]), len(spec["cards"]["discard"])))
