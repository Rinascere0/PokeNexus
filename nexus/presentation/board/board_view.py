"""棋盘控件（设计 06 §5）：自绘 9×9。界面只把板面模型、高亮、路径、飘字交给它来画。

层次（paintEvent 的顺序）：地形 → 最后已知位置 → 高亮 → 路径 → 单位 → 行列坐标 → 飘字。
格尺寸 = min(可用宽, 可用高) // 9，随窗口缩放。

"全图调试"（开发菜单）另有独立的一层：品红色角标写出暗格里的真实内容、虚线框标出这个观看者
还不知道的单位。它只由对局屏在开发模式下显式打开时才设置，平时是空的。
"""

from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import QWidget

from .. import theme
from ..assets import AssetStore
from ..view_model import BoardModel
from .tile_painter import draw_tile
from .unit_sprite import draw_ghost, draw_unit

BOARD = 9
FLOAT_MS = 1100          # 飘字停留的毫秒数
FX_MS = 260              # 属性特效图飞行的时间
SIDE_LABEL = {0: "蓝", 1: "红"}     # 全图调试里隐藏单位的阵营前缀
MARGIN = 26                       # 棋盘四周留给行列坐标的像素
DIM = QColor(10, 13, 20, 150)     # 调暗一层（部署屏：只让可以落子的格保持明亮）


class Floater(object):
    __slots__ = ("tile", "text", "color", "age")

    def __init__(self, tile: int, text: str, color: str) -> None:
        self.tile = tile
        self.text = text
        self.color = color
        self.age = 0


class BoardView(QWidget):
    tileClicked = pyqtSignal(int, int)      # 格 ID, 鼠标键（0 左键，2 右键）
    tileHovered = pyqtSignal(int)
    hoverLeft = pyqtSignal()

    def __init__(self, assets: AssetStore, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("board")
        self.setMinimumSize(324, 324)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.assets = assets
        self.model = BoardModel()
        self.viewer = None  # type: Optional[int]
        self.highlights = {}  # type: Dict[int, str]       # 格 → "move" / "range" / "target" / "deploy" / "hover"
        self.paths = []  # type: List[List[int]]
        self.selected = None  # type: Optional[str]        # 选中的单位键
        self.badges = {}  # type: Dict[int, str]           # 格上的额外角标（部署步骤等）
        self.floaters = []  # type: List[Floater]
        self.sliding = None  # type: Optional[Tuple[str, List[int], float]]   # (单位键, 途经的格, 进度 0..1)
        self.banner = None  # type: Optional[str]            # 棋盘中央的横幅（轮次、宣言、终局……）
        self.fx = None  # type: Optional[Tuple[QPixmap, QPointF, QPointF, int]]   # 飞行中的特效图
        self.show_coordinates = True
        self.dimmed = set()  # type: set                           # 调暗的格（与当前操作无关的格）
        self.debug_labels = {}  # type: Dict[int, str]             # 全图调试：格 → 真实内容的角标
        self.debug_units = []  # type: List[Tuple[int, str, int]]      # 全图调试：(格, 名字, 阵营)
        self.frame = 0
        self._hover = None  # type: Optional[int]
        # 地形层的缓存：(签名, 图)。签名是板面内容与几何的摘要——相同就复用，变了才重画
        self._ground_cache = None  # type: Optional[Tuple[tuple, QPixmap]]
        self._timer = QTimer(self)
        self._timer.setInterval(assets.FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------------ 几何
    def _margin(self) -> int:
        """棋盘四周留给行列坐标的空白：坐标画在棋盘外侧，不能被窗口边裁掉。"""
        return MARGIN if self.show_coordinates else 4

    def cell_size(self) -> int:
        margin = self._margin()
        return max(1, min(self.width(), self.height()) - 2 * margin) // BOARD

    def _origin(self) -> QPoint:
        side = self.cell_size()
        margin = self._margin()
        return QPoint(margin + (self.width() - 2 * margin - side * BOARD) // 2,
                      margin + (self.height() - 2 * margin - side * BOARD) // 2)

    def tile_rect(self, tile: int) -> QRectF:
        side = self.cell_size()
        origin = self._origin()
        return QRectF(origin.x() + (tile % BOARD) * side, origin.y() + (tile // BOARD) * side, side, side)

    def tile_at(self, position: QPoint) -> Optional[int]:
        side = self.cell_size()
        origin = self._origin()
        x, y = position.x() - origin.x(), position.y() - origin.y()
        if side <= 0 or not (0 <= x < side * BOARD and 0 <= y < side * BOARD):
            return None
        return (y // side) * BOARD + x // side

    def unit_center(self, key: str) -> QPointF:
        """某个单位此刻在控件上的位置（特效动画用）。"""
        unit = self.model.unit_by_key(key)
        if unit is None or unit.position is None:
            return QPointF(self.width() / 2.0, self.height() / 2.0)
        return self.tile_rect(unit.position).center()

    # ------------------------------------------------------------------ 状态
    def set_model(self, model: BoardModel, viewer: Optional[int] = None) -> None:
        self.model = model
        self.viewer = viewer
        self.sliding = None
        self.update()

    def clear(self) -> None:
        """抹掉板面上的一切（交接前调用：不能留着上一位的任何信息）。
        地形层的缓存图也一并丢掉：上面画着上一位玩家的情报标记（? / 线索 / 已识别）。"""
        self.model = BoardModel()
        self._ground_cache = None
        self.viewer = None
        self.highlights, self.paths, self.badges, self.floaters = {}, [], {}, []
        self.selected, self.sliding, self._hover, self.banner, self.fx = None, None, None, None, None
        self.debug_labels, self.debug_units = {}, []
        self.dimmed = set()
        self.update()

    def set_dimmed(self, tiles) -> None:
        """把这些格调暗一层（部署屏用：只让可以落子的格保持明亮）。传空集合恢复。"""
        self.dimmed = set(tiles)
        self.update()

    def set_debug(self, labels: Dict[int, str], units: List[Tuple[int, str, int]]) -> None:
        """全图调试层。传空表示关掉。"""
        self.debug_labels = dict(labels)
        self.debug_units = list(units)
        self.update()

    def set_highlights(self, highlights: Dict[int, str]) -> None:
        self.highlights = dict(highlights)
        self.update()

    def set_paths(self, paths: List[List[int]]) -> None:
        self.paths = [list(p) for p in paths]
        self.update()

    def set_selected(self, key: Optional[str]) -> None:
        self.selected = key
        self.update()

    def set_badges(self, badges: Dict[int, str]) -> None:
        self.badges = dict(badges)
        self.update()

    def add_floater(self, tile: int, text: str, color: str) -> None:
        self.floaters.append(Floater(tile, text, color))
        self.update()

    def slide(self, key: str, path: List[int], progress: float) -> None:
        """让一个单位沿 path 滑动：progress 为 0..1；传 None 结束滑动。"""
        self.sliding = None if path is None else (key, list(path), max(0.0, min(1.0, progress)))
        self.update()

    def set_banner(self, text: Optional[str]) -> None:
        self.banner = text
        self.update()

    def launch_fx(self, pixmap: QPixmap, start: QPointF, end: QPointF) -> None:
        """让一张特效图从 start 飞到 end。"""
        self.fx = (pixmap, start, end, 0)
        self.update()

    def _tick(self) -> None:
        """精灵时钟：推进帧号、让飘字变老。"""
        self.frame += 1
        for floater in self.floaters:
            floater.age += self._timer.interval()
        self.floaters = [f for f in self.floaters if f.age < FLOAT_MS]
        if self.fx is not None:
            self.fx = (self.fx[0], self.fx[1], self.fx[2], self.fx[3] + self._timer.interval())
            if self.fx[3] >= FX_MS:
                self.fx = None
        self.update()

    # ------------------------------------------------------------------ 绘制
    def _ground(self, origin: QPoint, side: int) -> QPixmap:
        """地形、场地、控制、暗格标记与行列坐标，画在一张缓存图上。

        这一层只在换了一份板面、改了尺寸或坐标开关时才变，而高亮、路径、单位每一步都在变：
        动画期间每一帧都要重画整个棋盘，没有缓存的话每一帧都把 81 格的纹理与文字重描一遍。"""
        signature = (side, origin.x(), origin.y(), self.show_coordinates, self.devicePixelRatioF(),
                     tuple((t.terrain, t.dark, t.glyph, t.owner) for t in self.model.tiles),
                     tuple((t.id, t.field["kind"]) for t in self.model.tiles if t.field))
        cached = self._ground_cache
        if cached is not None and cached[0] == signature:
            return cached[1]
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(self.size() * ratio)
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(QColor(theme.BORDER), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(origin.x() - 2, origin.y() - 2, side * BOARD + 4, side * BOARD + 4)
        for tile in self.model.tiles:
            draw_tile(painter, self.tile_rect(tile.id), tile)
        if self.show_coordinates:
            painter.setPen(QPen(QColor(theme.MUTED)))
            painter.setFont(theme.font(max(8, int(side * 0.20))))
            for index in range(BOARD):
                painter.drawText(QRectF(origin.x() + index * side, origin.y() - side * 0.34, side, side * 0.30),
                                 Qt.AlignCenter, "ABCDEFGHI"[index])
                painter.drawText(QRectF(origin.x() - side * 0.38, origin.y() + index * side, side * 0.34, side),
                                 Qt.AlignCenter, str(index + 1))
        painter.end()
        self._ground_cache = (signature, pixmap)
        return pixmap

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.BG))
        side = self.cell_size()
        if side < 4:
            return
        painter.setRenderHint(QPainter.Antialiasing, True)
        origin = self._origin()
        painter.drawPixmap(0, 0, self._ground(origin, side))
        for token, tile, name in self.model.ghosts:
            draw_ghost(painter, self.tile_rect(tile), "%s %s" % (name, token))
        for tile, kind in self.highlights.items():
            _draw_highlight(painter, self.tile_rect(tile), kind, side)
        for tile in self.dimmed:
            painter.fillRect(self.tile_rect(tile), DIM)
        painter.setBrush(Qt.NoBrush)
        for path in self.paths:
            line = QPolygonF([self.tile_rect(t).center() for t in path])
            if len(path) >= 2:
                painter.setPen(QPen(theme.HIGHLIGHT["path"], side * 0.10, Qt.SolidLine, Qt.RoundCap))
                painter.drawPolyline(line)
                _draw_arrowhead(painter, self.tile_rect(path[-1]), line[-2], line[-1])
        for tile, name, owner in self.debug_units:
            draw_ghost(painter, self.tile_rect(tile), "%s %s" % (SIDE_LABEL.get(owner, ""), name),
                       color="#ff5fd2")
        sliding_key = self.sliding[0] if self.sliding else None
        for unit in self.model.units:
            if unit.position is None or unit.key == sliding_key:
                continue
            draw_unit(painter, self.tile_rect(unit.position), unit, self.assets, self.frame,
                      selected=(unit.key == self.selected))
        if self.sliding:
            self._draw_sliding(painter)
        for tile, text in self.badges.items():
            rect = self.tile_rect(tile)
            painter.setPen(QPen(QColor("#0b2b1c")))
            painter.setBrush(QColor(theme.GREEN))
            badge = QRectF(rect.right() - side * 0.30, rect.top(), side * 0.30, side * 0.26)
            painter.drawRoundedRect(badge, 3, 3)
            painter.setFont(theme.font(max(8, int(side * 0.18)), bold=True))
            painter.drawText(badge, Qt.AlignCenter, text)
        for tile, text in self.debug_labels.items():
            rect = self.tile_rect(tile)
            badge = QRectF(rect.left(), rect.top(), side * 0.78, side * 0.22)
            painter.setPen(QPen(QColor("#3a0f33")))
            painter.setBrush(QColor("#ff5fd2"))
            painter.drawRoundedRect(badge, 3, 3)
            painter.setFont(theme.font(max(7, int(side * 0.15)), bold=True))
            painter.drawText(badge, Qt.AlignCenter, text)
        if self.banner:
            painter.setOpacity(0.86)
            painter.setPen(QPen(QColor(theme.ACCENT), 2))
            painter.setBrush(QColor(theme.PANEL))
            band = QRectF(origin.x() + side * 0.5, origin.y() + side * BOARD * 0.40, side * 8.0, side * 1.3)
            painter.drawRoundedRect(band, 8, 8)
            painter.setOpacity(1.0)
            painter.setPen(QPen(QColor(theme.ACCENT)))
            painter.setFont(theme.font(max(12, int(side * 0.46)), bold=True))
            painter.drawText(band, Qt.AlignCenter, self.banner)
        if self.fx is not None:
            pixmap, start, end, age = self.fx
            ratio = min(1.0, age / float(FX_MS))
            at = QPointF(start.x() + (end.x() - start.x()) * ratio, start.y() + (end.y() - start.y()) * ratio)
            painter.setOpacity(1.0 - 0.6 * ratio)
            painter.drawPixmap(at - QPointF(pixmap.width() / 2.0, pixmap.height() / 2.0), pixmap)
            painter.setOpacity(1.0)
        for floater in self.floaters:
            rise = (floater.age / float(FLOAT_MS)) * side * 0.9
            rect = self.tile_rect(floater.tile).translated(0, -rise).adjusted(-side, 0, side, 0)
            painter.setOpacity(1.0 - (floater.age / float(FLOAT_MS)) ** 2)
            painter.setFont(theme.font(max(10, int(side * 0.30)), bold=True))
            painter.setPen(QPen(QColor("#0b0f17")))
            for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                painter.drawText(rect.translated(dx, dy), Qt.AlignCenter, floater.text)
            painter.setPen(QPen(QColor(floater.color)))
            painter.drawText(rect, Qt.AlignCenter, floater.text)
            painter.setOpacity(1.0)

    def _draw_sliding(self, painter: QPainter) -> None:
        key, path, progress = self.sliding  # type: ignore[misc]
        unit = self.model.unit_by_key(key)
        if unit is None or len(path) < 2:
            self.sliding = None
            return
        span = (len(path) - 1) * progress
        index = min(len(path) - 2, int(span))
        fraction = span - index
        start, end = self.tile_rect(path[index]), self.tile_rect(path[index + 1])
        shift = QPointF((end.center().x() - start.center().x()) * fraction,
                        (end.center().y() - start.center().y()) * fraction)
        draw_unit(painter, start, unit, self.assets, self.frame, selected=(key == self.selected), shift=shift)

    # ------------------------------------------------------------------ 鼠标
    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        tile = self.tile_at(event.pos())
        if tile == self._hover:
            return
        self._hover = tile
        if tile is None:
            self.hoverLeft.emit()
        else:
            self.tileHovered.emit(tile)

    def leaveEvent(self, _event) -> None:  # type: ignore[override]
        self._hover = None
        self.hoverLeft.emit()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        tile = self.tile_at(event.pos())
        if tile is not None:
            self.tileClicked.emit(tile, event.button())


def _draw_highlight(painter: QPainter, rect: QRectF, kind: str, side: float) -> None:
    """一格上的操作标记（《UI 优化方案》§5 的视觉语法）：淡淡的底色之外，
    合法移动 / 探索 / 部署是四角的角框（青 / 金 / 蓝），攻击范围与目标是一圈珊瑚色描边，
    悬停是一圈细白描边——状态不靠反复叠加半透明色表达。"""
    painter.fillRect(rect, theme.HIGHLIGHT.get(kind, theme.HIGHLIGHT["hover"]))
    if kind not in theme.OUTLINE:
        return
    color = QColor(theme.OUTLINE[kind])
    if kind in ("target", "start"):
        painter.setPen(QPen(color, max(2.0, side * 0.055)))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(1.5, 1.5, -1.5, -1.5))
        return
    _brackets(painter, rect.adjusted(1.0, 1.0, -1.0, -1.0), color, max(1.6, side * 0.05), length=side * 0.24)


def _brackets(painter: QPainter, rect: QRectF, color: QColor, width: float, length: float) -> None:
    """四个角的 L 形角框。"""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    painter.setPen(QPen(color, width, Qt.SolidLine, Qt.FlatCap))
    painter.setBrush(Qt.NoBrush)
    for cx, cy, dx, dy in ((left, top, 1, 1), (right, top, -1, 1), (left, bottom, 1, -1), (right, bottom, -1, -1)):
        painter.drawLine(QPointF(cx, cy), QPointF(cx + dx * length, cy))
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * length))


def _draw_arrowhead(painter: QPainter, rect: QRectF, previous: QPointF, last: QPointF) -> None:
    """路径终点的箭头：方向取最后一段的走向，尺寸约占半格。"""
    dx, dy = last.x() - previous.x(), last.y() - previous.y()
    norm = (dx * dx + dy * dy) ** 0.5
    if norm <= 0.001:
        return
    dx, dy = dx / norm, dy / norm
    size = rect.width() * 0.22
    tip = QPointF(last.x() + dx * size * 0.9, last.y() + dy * size * 0.9)
    back = QPointF(-dy, dx)
    points = QPolygonF((tip, QPointF(last.x() - dx * size * 0.6 + back.x() * size * 0.5,
                                     last.y() - dy * size * 0.6 + back.y() * size * 0.5),
                        QPointF(last.x() - dx * size * 0.6 - back.x() * size * 0.5,
                                last.y() - dy * size * 0.6 - back.y() * size * 0.5)))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(theme.HIGHLIGHT["path"]))
    painter.drawPolygon(points)
