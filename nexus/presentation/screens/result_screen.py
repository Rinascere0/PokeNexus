"""结算屏（设计 06 §4）：获胜方与路线、终局分拆分表、对局统计、双方完整阵容（各带强化与 AP 消耗的明细），
以及全知的最终局面。

只在对局结束后进入：数据是全知视图（`MatchController.spectator_view`），此时所有隐藏信息都已公开。
按钮：再来一局 / 保存回放 / 全知回放 / 主菜单。文字表的内容在 ``result_text.py``。
"""

from typing import Any, Dict, Optional

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                             QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import theme
from ..assets import AssetStore
from ..board.board_view import BoardView
from ..panels import Scroller, label
from ..panels.unit_panel import UnitPanel
from ..view_model import build_spectator_board, get_registry, side_name, spectator_tile_lines
from ..result_text import detail_lines, headline, roster_rows, stat_table, vp_table


def _heading(text: str, name: str = "") -> QLabel:
    widget = label(text, name=name)
    widget.setProperty("heading", True)
    return widget


#: 一列里文字两侧至少留出的宽度。单元格两侧各留 3 像素，表头两侧各留 4 像素（样式表），再加 1 像素网格线——都够
CELL_PADDING = 12
#: 结算屏右栏之外，棋盘至少要有的宽度（与布局测试里的下限一致）；竖向滚动条的宽度（样式表里定的）
BOARD_MINIMUM = 324
SCROLLBAR = 10
VP_HEADERS, STAT_HEADERS, ROSTER_HEADERS = ["计分项与规则", "蓝方", "红方"], ["统计项", "蓝方", "红方"] * 2, [
    "单位", "定位", "状态", "位置", "XP", "RP"]
VP_MINIMUM, STAT_MINIMUM, ROSTER_MINIMUM = [230, 44, 44], [96, 44, 44] * 2, [150, 56, 52, 44, 40, 40]


def _table(name: str) -> QTableWidget:
    """只读的表格：列宽由 ``column_widths`` 按文字宽度算，行高比字体高一点，自己不出滚动条。"""
    table = QTableWidget()
    table.setObjectName(name)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setFocusPolicy(Qt.NoFocus)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.setWordWrap(False)
    rows = table.verticalHeader()
    rows.setVisible(False)
    rows.setMinimumSectionSize(14)                   # 样式默认的最小行高偏大（随屏幕缩放会到三十多像素）
    table.ensurePolished()                          # 行高、列宽都要量字体：先让样式表的字体生效
    metrics = table.fontMetrics()                   # （没生效之前量到的是另一种字体，行高会差好几个像素）
    rows.setDefaultSectionSize(max(22, metrics.ascent() + metrics.descent() + 1))
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    table.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
    return table


def text_width(metrics, text: str) -> int:
    return metrics.horizontalAdvance(str(text)) if text else 0


def column_widths(table: QTableWidget, headers: list, minimums: list, *contents) -> list:
    """每一列的宽度：表头与各行的文字里最宽的一个，加两侧留白，不小于 ``minimums``。
    文字有多宽取自当前字体——屏幕缩放（125%、150%）下字会变大，写死的列宽会把字截掉。
    表头是粗体，按表头自己的字体量。``contents`` 是这张表要放得下的内容（每份是一组行），
    可以给好几份——左右两张表用同一组列宽的时候。"""
    metrics, header = table.fontMetrics(), table.horizontalHeader().fontMetrics()
    widths = []
    for column, minimum in enumerate(minimums):
        cells = [text_width(metrics, row[column]) for rows in contents for row in rows if len(row) > column]
        widest = max(cells + [text_width(header, headers[column])])       # 表头的留白比单元格多 1 像素，仍在留白之内
        widths.append(max(minimum, widest + CELL_PADDING))
    return widths


def fill(table: QTableWidget, headers: list, widths: list, rows: list, align: tuple,
         notes: Optional[Dict[tuple, str]] = None) -> None:
    """填表：列宽固定（表格宽度 = 各列之和）；``align`` 里的列右对齐（数字），其余左对齐；
    ``notes`` 里有的格带悬停附注。表格高度等显示之后再定（``fit_tables``）。"""
    table.clear()
    table.setColumnCount(len(headers))
    table.setRowCount(len(rows))
    table.setHorizontalHeaderLabels(headers)
    table.setFixedWidth(sum(widths) + 8)
    for column, width in enumerate(widths):
        table.setColumnWidth(column, width)
    for row, cells in enumerate(rows):
        for column, text in enumerate(cells):
            item = QTableWidgetItem(text)
            side = Qt.AlignRight if column in align else Qt.AlignLeft
            item.setTextAlignment(side | Qt.AlignVCenter)
            note = (notes or {}).get((row, column))
            if note:
                item.setToolTip(note)
            table.setItem(row, column, item)


def fit_tables(table: QTableWidget) -> None:
    """让表格的高度正好装下表头和全部行。表头高度随字体（也就是随屏幕缩放）变化，所以要现量。"""
    header = table.horizontalHeader()
    table.setFixedHeight(max(header.height(), header.sizeHint().height())
                         + table.verticalHeader().defaultSectionSize() * max(1, table.rowCount()) + 2)


class ResultScreen(QWidget):
    againRequested = pyqtSignal()
    saveReplayRequested = pyqtSignal()
    spectateRequested = pyqtSignal()
    menuRequested = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("result_screen")
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)
        self.head = label("", name="result_head", wrap=True)
        self.head.setProperty("title", True)
        self.sub = label("", name="result_sub", muted=True, wrap=True)
        root.addWidget(self.head)
        root.addWidget(self.sub)
        middle = QHBoxLayout()
        middle.setSpacing(8)
        self.board = BoardView(assets)
        self.board.tileHovered.connect(self._hovered)
        middle.addWidget(self.board, 1)
        side = self.side = QWidget()          # 右栏：宽度按表格的实际需要定（见 ``_fit_side``）
        self.side.setFixedWidth(770)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        # 四张表排成 2×2，放在一个滚动区里：窗口矮的时候整体滚动，表格自己不出滚动条
        self.vp, self.stats = _table("result_vp"), _table("result_stats")
        self.rosters = {0: _table("result_roster_0"), 1: _table("result_roster_1")}  # type: Dict[int, QTableWidget]
        self.roster_titles = {}  # type: Dict[int, QLabel]
        grid = QGridLayout()
        grid.setSpacing(8)
        grid.addWidget(_heading("终局分拆分"), 0, 0)
        grid.addWidget(self.vp, 1, 0)
        grid.addWidget(_heading("对局统计"), 0, 1)
        grid.addWidget(self.stats, 1, 1)
        for column_index, owner in enumerate((0, 1)):
            self.roster_titles[owner] = _heading("", "result_roster_title_%d" % owner)
            grid.addWidget(self.roster_titles[owner], 2, column_index)
            grid.addWidget(self.rosters[owner], 3, column_index)
        # 每一方阵容下面的明细：拿了哪些强化、AP 花在了哪几类行动上（表里放不下的两项统计）
        self.details = {}  # type: Dict[int, QLabel]
        for column_index, owner in enumerate((0, 1)):
            self.details[owner] = label("", "result_detail_%d" % owner, muted=True, wrap=True, small=True)
            grid.addWidget(self.details[owner], 4, column_index)
        self.scroller = Scroller("result_scroll")
        self.scroller.box.addLayout(grid)
        self.scroller.box.addStretch(1)
        column.addWidget(self.scroller, 1)
        self.unit_panel = UnitPanel(assets)
        self.unit_panel.setFixedHeight(150)
        column.addWidget(self.unit_panel)
        middle.addWidget(side)
        root.addLayout(middle, 1)
        bottom = QHBoxLayout()
        signals = {"result_again": self.againRequested, "result_save_replay": self.saveReplayRequested,
                   "result_spectate": self.spectateRequested, "result_menu": self.menuRequested}
        self.buttons = {}  # type: Dict[str, QPushButton]
        for name, text in (("result_again", "再来一局"), ("result_save_replay", "保存回放"),
                           ("result_spectate", "全知回放"), ("result_menu", "主菜单")):
            button = QPushButton(text)
            button.setObjectName(name)
            button.setProperty("primary", name == "result_again")
            button.clicked.connect(lambda _checked=False, source=signals[name]: source.emit())
            bottom.addWidget(button)
            self.buttons[name] = button
        self.note = label("", name="result_note", muted=True, wrap=True)
        bottom.addWidget(self.note, 1)
        root.addLayout(bottom)
        self.spec = None  # type: Optional[Dict[str, Any]]
        self.clear()

    @property
    def tables(self) -> list:
        return [self.vp, self.stats] + list(self.rosters.values())

    def clear(self) -> None:
        self.spec = None
        for widget in (self.head, self.sub, self.note):
            widget.setText("")
        self.board.clear()
        self.unit_panel.show_tile(["", ""])
        for table in self.tables:
            table.clearContents()
            table.setRowCount(0)
        for heading in self.roster_titles.values():
            heading.setText("")
            heading.setToolTip("")
        for widget in self.details.values():
            widget.setText("")

    def set_view(self, spec: Dict[str, Any]) -> None:
        """全知视图。"""
        self.spec = spec
        result = spec["result"]
        color = theme.TEXT if result["winner"] is None else theme.SIDE_COLOR[int(result["winner"])]
        self.head.setText("<span style='color:%s'>%s</span>" % (color, headline(result)))
        self.sub.setText("终局分：蓝方 %d · 红方 %d　·　对局在第 %d 轮结束　·　棋盘是全知的最终局面："
                         "暗格里的内容与双方所有单位的位置都已经公开，悬停可看详情。" % (
                             int(result["vp"][0]["total"]), int(result["vp"][1]["total"]), int(spec["meta"]["round"])))
        vp = vp_table(result)
        fill(self.vp, VP_HEADERS, column_widths(self.vp, VP_HEADERS, VP_MINIMUM, vp), vp, (1, 2))
        stats, notes = stat_table(spec)
        fill(self.stats, STAT_HEADERS, column_widths(self.stats, STAT_HEADERS, STAT_MINIMUM, stats), stats,
             (1, 2, 4, 5), notes)
        rosters = dict((owner, roster_rows(spec, owner)) for owner in (0, 1))   # 两张阵容表用同一组列宽，左右对齐
        for owner, table in self.rosters.items():
            fill(table, ROSTER_HEADERS, column_widths(table, ROSTER_HEADERS, ROSTER_MINIMUM, rosters[0], rosters[1]),
                 rosters[owner], (4, 5))
            self.roster_titles[owner].setText("<span style='color:%s'>%s 的阵容</span>" % (
                theme.SIDE_COLOR[owner], side_name(owner)))
            self.roster_titles[owner].setToolTip("「A ← B」表示 A 是选秀时的 B 进化而来的")
            self.details[owner].setText("\n".join(detail_lines(spec, owner)))
        self.board.set_model(build_spectator_board(spec, get_registry()), None)
        self.unit_panel.show_tile(["", "悬停棋盘查看每一格的真实内容与单位。"])
        for table in self.tables:
            fit_tables(table)
        self._fit_side()
        self.scroller.refit()
        QTimer.singleShot(0, self._fit_after_show)

    def _fit_after_show(self) -> None:
        """表格显示之后表头的实际高度才量得准：再定一次高度。"""
        for table in self.tables:
            fit_tables(table)
        self._fit_side()
        self.scroller.refit()

    def side_needed(self) -> int:
        """右栏装下并排的两张表（连同布局自己的边距，以及内容比视口高时才出现的竖向滚动条）所需的宽度。
        直接量表格区内容的布局，边距是多少不在这里重算。"""
        inner = self.scroller.widget()
        layout = inner.layout() if inner is not None else None
        content = layout.minimumSize().width() if layout is not None else 0
        return content + SCROLLBAR + 2

    def _fit_side(self) -> None:
        """右栏正好装得下四张表。窗口窄到再宽就会把棋盘挤到最小尺寸（``BOARD_MINIMUM``）以下时不再加宽，
        表格区改为可以横向滚动——表里的字宁可滚动也不截掉。"""
        if self.spec is None:
            return
        needed = self.side_needed()
        width = max(BOARD_MINIMUM, min(needed, self.width() - BOARD_MINIMUM - 36))
        self.side.setFixedWidth(width)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if width < needed else Qt.ScrollBarAlwaysOff)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._fit_side()

    def _hovered(self, tile: int) -> None:
        if self.spec is not None:
            self.unit_panel.show_tile(spectator_tile_lines(self.spec, tile))
