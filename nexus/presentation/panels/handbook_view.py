"""情报手册（规格书 §13：对局屏要显示"情报手册"）：对局屏里可以用顶栏按钮开关的一栏。

这里没有一样是哪一方的私有信息，除了"你的情报"一行——它只统计当前这位玩家自己的投影，``clear()`` 会把它清掉
（换观看者之前主窗口会清屏）。其余都是公开的规则说明：
- 棋盘图例：棋盘上各个标记的含义。标记与名称取自绘制时用的表（线索字、类别字、地形与异常的标注字），不另抄一份；
  同一份 ``legend_groups`` 也生成棋盘正下方那一行简短图例（``board_legend``）。其后是地形、场地、天气的作用
- 情报等级、胜利条件、行动经济、异常状态：``handbook_text.reference_sections``，数值来自规则集
"""

from typing import Any, Dict, List, Tuple

from PyQt5.QtWidgets import QFrame, QVBoxLayout

from .. import theme
from ..board.tile_painter import FIELD_STYLE
from ..handbook_text import board_rules_lines, intel_summary, reference_sections
from ..view_model import CLUE_GLYPH, CLUE_TEXT, FIELD_NAMES, KIND_GLYPH, KIND_TEXT, STATUS_NAMES, TERRAIN_NAMES
from . import Scroller, label

#: 图例里列出的暗格类别（雷电球、拟态和"危险"共用同一个标记，不重复列）
LEGEND_KINDS = ("item", "fragment", "rift", "danger", "empty")
Pairs = List[Tuple[str, str]]          # [(标记, 含义)]


def legend_groups() -> List[Tuple[str, Pairs]]:
    """(一组标记的名字, [(标记, 含义)])：线索、已识别的类别、地形、场地、异常。顺序与绘制用的表一致。"""
    return [
        ("线索", [(CLUE_GLYPH[name], text) for name, text in CLUE_TEXT.items()]),
        ("已识别", [(KIND_GLYPH[name], KIND_TEXT[name]) for name in LEGEND_KINDS]),
        ("地形", [(theme.TERRAIN[name][1], text) for name, text in TERRAIN_NAMES.items() if theme.TERRAIN[name][1]]),
        ("场地", [(FIELD_STYLE[name][1], text) for name, text in FIELD_NAMES.items()]),
        ("异常", [(theme.STATUS_TAG[name][0], text) for name, text in STATUS_NAMES.items()]),
    ]


def _pairs(items: Pairs) -> str:
    return " · ".join("%s %s" % (mark, meaning) for mark, meaning in items)


def map_terrains(registry) -> set:
    """这张地图上出现过的地形（投影里的写法：小写的键）。"""
    return set(terrain.name.lower() for terrain in registry.terrain)


def board_legend(terrains) -> str:
    """棋盘正下方的简短图例，两行：暗格与线索一行，已识别的类别与这张地图上有的地形（``terrains``）一行。
    换行的位置写死在这里——让它自动换行的话，"危 险"这种标记和名称会被拆到两行上。"""
    (clue, clue_items), (identified, kind_items), (land, _items) = legend_groups()[:3]
    lands = [(theme.TERRAIN[name][1], text) for name, text in TERRAIN_NAMES.items()
             if name in terrains and theme.TERRAIN[name][1]]
    return "? 未知暗格　%s：%s\n%s：%s　%s：%s" % (clue, _pairs(clue_items), identified, _pairs(kind_items),
                                                land, _pairs(lands))


def legend_lines() -> List[str]:
    """情报手册里的棋盘图例：每一行是一类标记。"""
    clue, identified, terrain, field, status = legend_groups()
    return [
        "? 暗格：内容未知，只知道地形",
        "线索（L1）：" + _pairs(clue[1]),
        "已识别（L2 / L3）：" + _pairs(identified[1]),
        "地形：" + _pairs(terrain[1]) + "（平地没有标注字）",
        "场地：" + _pairs(field[1]),
        "异常：" + _pairs(status[1]),
        "单位：蓝方圆形底座、红方菱形底座，各带「蓝 / 红」标签；半透明的是己方已定位的休眠伙伴；"
        "身份未知的可见敌人只画剪影，并带令牌（T1、T2……）；虚线框是最后已知位置，不代表它现在还在那里",
    ]


class HandbookView(QFrame):
    def __init__(self, ruleset, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("handbook")
        self.setProperty("panel", True)
        self.setFixedWidth(360)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(4)
        heading = label("情报手册", name="handbook_title")
        heading.setProperty("heading", True)
        outer.addWidget(heading)
        self.scroller = Scroller("handbook_scroll")
        outer.addWidget(self.scroller, 1)
        self._section("棋盘图例", legend_lines() + board_rules_lines(ruleset))
        self.summary = label("", name="handbook_summary", wrap=True, small=True, bold=True)
        self.scroller.box.addWidget(self.summary)
        for title, lines in reference_sections(ruleset):
            self._section(title, lines)
        self.scroller.box.addStretch(1)

    def _section(self, title: str, lines: List[str]) -> None:
        head = label(title, name="handbook_heading", wrap=True, bold=True)
        self.scroller.box.addWidget(head)
        for text in lines:
            self.scroller.box.addWidget(label(text, name="handbook_text", wrap=True, small=True))

    def show_view(self, view: Dict[str, Any]) -> None:
        """换上当前观看者的投影：只影响"你的情报"一行。"""
        self.summary.setText(intel_summary(view))
        self.scroller.refit()

    def clear(self) -> None:
        """换观看者之前：抹掉"你的情报"（那是上一位玩家的私有信息）。其余内容是公开的规则说明，不动。"""
        self.summary.setText("")
        self.scroller.refit()
