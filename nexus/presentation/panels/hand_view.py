"""手牌区（设计 06 §2）：手牌（只有当前观看者自己的）、碎片、牌库与弃牌堆。

手牌是私有信息：交接前必须 ``clear()``。
"""

from typing import Any, Dict, List

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QPushButton

from ..view_model import card_text, get_registry, side_name
from . import PanelBase, Scroller, label


class HandView(PanelBase):
    cardClicked = pyqtSignal(int)        # 卡实例 ID：点一张 = 想用它

    def __init__(self, parent=None) -> None:
        super().__init__("手牌", "hand_view", parent, stretch=False)
        self.setMinimumHeight(96)
        self.scroller = Scroller("hand_scroll")
        self.cards_box = self.scroller.box
        self.body.addWidget(self.scroller, 1)
        self.resources = label("", name="hand_resources", muted=True, wrap=True)
        self.body.addWidget(self.resources)
        self._buttons = []  # type: List[QPushButton]
        self.clear()

    def clear(self) -> None:
        self._drop()
        self.scroller.refit()
        self.resources.setText("")

    def _drop(self) -> None:
        """把手牌按钮从窗口的控件树里摘掉再销毁：之后 ``findChild`` 找不到带旧手牌文字的按钮。"""
        for button in self._buttons:
            self.cards_box.removeWidget(button)
            button.hide()
            button.setParent(None)
            button.deleteLater()
        self._buttons = []

    def set_view(self, view: Dict[str, Any]) -> None:
        self._drop()
        you, cards = view["you"], view["cards"]
        for card in you["hand"]:
            button = QPushButton("%s\n%d AP" % (card["name"], card["ap"]))
            button.setObjectName("card_%d" % card["instance"])
            button.setMinimumHeight(40)
            button.setToolTip(card_text(card))
            button.clicked.connect(lambda _checked=False, instance=card["instance"]: self.cardClicked.emit(instance))
            self.cards_box.addWidget(button)
            self._buttons.append(button)
        rules = get_registry()
        names = [rules.cards[card_id].name if card_id in rules.cards else card_id for card_id in cards["discard"][:8]]
        self.resources.setText("手牌 %d/%d · 碎片 ×%d · 牌库 %d · 弃牌 %d%s" % (
            len(you["hand"]), int(view["meta"]["hand_limit"]), you["fragments"], cards["deck_count"],
            len(cards["discard"]), ("\n弃牌堆：" + "、".join(names)) if names else ""))
        self.scroller.refit()

    def buttons(self) -> List[QPushButton]:
        """手牌区里现在的牌面按钮。"""
        return list(self._buttons)

    def set_spectator(self, spec: Dict[str, Any]) -> None:
        """全知视角（全知回放）：双方的手牌都列出来，标明是谁的。这里只看不点。"""
        self._drop()
        for player in spec["players"]:
            for card in player["hand"]:
                button = QPushButton("%s · %s\n%d AP" % (side_name(player["id"]), card["name"], card["ap"]))
                button.setObjectName("spec_card_%d" % card["instance"])
                button.setMinimumHeight(40)
                button.setEnabled(False)
                button.setToolTip(card_text(card))
                self.cards_box.addWidget(button)
                self._buttons.append(button)
        self.resources.setText("牌库 %d · 弃牌 %d" % (len(spec["cards"]["deck"]), len(spec["cards"]["discard"])))
        self.scroller.refit()
