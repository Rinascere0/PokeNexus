"""棋盘格的绘制（设计 06 §5）：地形底图 → 局部场地 → 控制 → 暗格遮罩与情报标记。

全部程序化绘制，不依赖贴图。地形是一张低饱和的地图（《UI 优化方案》§5）：底色沉稳、
纹理画在中下部，中心留给棋子、线索与操作标记；地形除了颜色还各带一个标注字（草 / 台 / 水 / 桥 / 遗 / 核 / 壁），
阵营靠控制环的颜色加"蓝 / 红"文字区分——不只靠颜色。暗格按情报等级加不同颜色的角框：
问号是未知的淡色，线索（L1）金色、已识别（L2 / L3）青色——与棋盘图例同一套颜色。
"""

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF

from .. import theme
from ..view_model import CLUE_GLYPH, KIND_GLYPH, TileModel

#: 场地（颜色, 标注字）
FIELD_STYLE = {
    "fire": ("#ff7a3d", "火"), "wet": ("#5aa9ff", "湿"), "grass": ("#8fdc74", "草"),
    "smoke": ("#c3c9d6", "烟"), "ice": ("#bfefff", "冰"),
}
_CLUE_MARKS = frozenset(CLUE_GLYPH.values())          # L1：生 能 电 物 无
_KIND_MARKS = frozenset(KIND_GLYPH.values())          # L2 / L3：物 片 隙 危 空
_UNKNOWN_MARKS = frozenset(("?", ""))


def draw_tile(painter: QPainter, rect: QRectF, tile: TileModel, glyphs: bool = True) -> None:
    base, label = theme.TERRAIN.get(tile.terrain, theme.TERRAIN["plain"])
    side = rect.width()
    painter.fillRect(rect, QColor(base))
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    _texture(painter, rect, tile.terrain, side)
    if tile.field:
        color, mark = FIELD_STYLE.get(str(tile.field["kind"]), ("#ffffff", ""))
        painter.setOpacity(0.32)
        painter.fillRect(rect, QColor(color))
        painter.setOpacity(1.0)
        if glyphs and mark:
            painter.setPen(QPen(QColor("#10202c")))
            painter.setFont(theme.font(max(8, int(side * 0.20))))
            painter.drawText(rect.adjusted(3, 2, -3, -2), Qt.AlignTop | Qt.AlignLeft, mark)
    painter.restore()
    if tile.owner is not None and tile.terrain in ("relic", "core"):
        color = QColor(theme.SIDE_COLOR.get(tile.owner, theme.MUTED))
        painter.setPen(QPen(color, max(2.0, side * 0.055)))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(1.5, 1.5, -1.5, -1.5))
        painter.setPen(QPen(color))                      # 控制方的小旗字：不只靠颜色
        painter.setFont(theme.font(max(7, int(side * 0.17)), bold=True))
        painter.drawText(rect.adjusted(2, 2, -2, -2), Qt.AlignTop | Qt.AlignHCenter,
                         "蓝" if tile.owner == 0 else "红")
    if tile.dark:
        painter.fillRect(rect, theme.DARK_OVERLAY)
        _dark_accent(painter, rect, tile.glyph or "?", side)
        if glyphs:
            painter.setFont(theme.font(max(9, int(side * 0.30)), bold=True))
            _outline_text(painter, rect, tile.glyph or "?")
    painter.setPen(QPen(QColor(0, 0, 0, 60)))
    painter.drawLine(rect.bottomLeft(), rect.bottomRight())
    painter.drawLine(rect.topRight(), rect.bottomRight())
    if glyphs and label:
        painter.setPen(QPen(QColor(215, 228, 238, 120)))
        painter.setFont(theme.font(max(7, int(side * 0.17)), bold=True))
        painter.drawText(rect.adjusted(0, 0, -side * 0.06, -side * 0.04), Qt.AlignBottom | Qt.AlignRight, label)


def _dark_accent(painter: QPainter, rect: QRectF, glyph: str, side: float) -> None:
    """暗格的情报角框：未知没有角框；线索（L1）金色、已识别（L2 / L3）青色，与手册的图例一致。"""
    if glyph in _UNKNOWN_MARKS:
        return
    if glyph in _CLUE_MARKS:
        color = theme.ACCENT
    elif glyph in _KIND_MARKS:
        color = theme.CYAN
    else:
        return
    _brackets(painter, rect.adjusted(1.0, 1.0, -1.0, -1.0), QColor(color), max(1.4, side * 0.045),
              length=side * 0.20)


def _brackets(painter: QPainter, rect: QRectF, color: QColor, width: float, length: float) -> None:
    """四个角的 L 形角框：状态标记不用一整片半透明色盖在格子上。"""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    painter.setPen(QPen(color, width, Qt.SolidLine, Qt.FlatCap))
    painter.setBrush(Qt.NoBrush)
    for cx, cy, dx, dy in ((left, top, 1, 1), (right, top, -1, 1), (left, bottom, 1, -1), (right, bottom, -1, -1)):
        painter.drawLine(QPointF(cx, cy), QPointF(cx + dx * length, cy))
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * length))


def _outline_text(painter: QPainter, rect: QRectF, text: str) -> None:
    """带深色描边的字：草丛、水面这些有纹理的暗格上，白字不加描边会和纹理糊在一起。"""
    painter.setBrush(Qt.NoBrush)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        painter.setPen(QPen(QColor("#0b0f17")))
        painter.drawText(rect.translated(dx, dy), Qt.AlignCenter, text)
    painter.setPen(QPen(QColor("#f4f7fd")))
    painter.drawText(rect, Qt.AlignCenter, text)


def _texture(painter: QPainter, rect: QRectF, terrain: str, side: float) -> None:
    """地形纹理：平地点、草丛草簇、高台台阶、水域波纹、桥木板、遗迹石柱、核心晶体、岩壁碎石。
    都集中在中下部与边缘，中心留给棋子与标记。"""
    shade = QColor(0, 0, 0, 44)
    light = QColor(255, 255, 255, 30)
    left, top, right = rect.x(), rect.y(), rect.right()
    painter.setBrush(Qt.NoBrush)
    if terrain == "plain":
        painter.setPen(QPen(light, 1.2))
        for fx, fy in ((0.20, 0.62), (0.58, 0.74), (0.80, 0.58)):
            x, y = left + rect.width() * fx, top + rect.height() * fy
            painter.drawLine(QPointF(x, y), QPointF(x + side * 0.08, y))
    elif terrain == "grass":
        painter.setPen(QPen(QColor("#2c5233"), max(1.2, side * 0.03)))
        for fx in (0.16, 0.36, 0.58, 0.78):
            x = left + rect.width() * fx
            y = top + rect.height() * 0.66
            height = side * 0.20
            painter.drawLine(QPointF(x, y + height), QPointF(x, y))
            painter.drawLine(QPointF(x, y + height * 0.55), QPointF(x - side * 0.06, y + height * 0.15))
            painter.drawLine(QPointF(x, y + height * 0.4), QPointF(x + side * 0.06, y))
    elif terrain == "high":
        painter.setPen(QPen(shade, max(1.0, side * 0.03)))
        painter.drawRect(rect.adjusted(side * 0.10, side * 0.30, -side * 0.10, -side * 0.10))
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.drawLine(QPointF(left + side * 0.10, top + side * 0.30),
                         QPointF(right - side * 0.10, top + side * 0.30))
    elif terrain == "water":
        painter.setPen(QPen(QColor(190, 224, 248, 46), max(1.2, side * 0.03)))
        for fy in (0.52, 0.70, 0.86):
            y = top + rect.height() * fy
            painter.drawLine(QPointF(left + side * 0.10, y), QPointF(left + side * 0.42, y))
            painter.drawLine(QPointF(left + side * 0.54, y + side * 0.03), QPointF(right - side * 0.10, y + side * 0.03))
    elif terrain == "bridge":
        painter.setPen(QPen(QColor("#3a2c18"), max(1.0, side * 0.03)))
        for fy in (0.3, 0.5, 0.7, 0.88):
            y = top + rect.height() * fy
            painter.drawLine(QPointF(left + side * 0.06, y), QPointF(right - side * 0.06, y))
        painter.setPen(QPen(QColor("#caa06a"), max(1.0, side * 0.02)))
        painter.drawRect(rect.adjusted(side * 0.05, side * 0.12, -side * 0.05, -side * 0.06))
    elif terrain == "relic":
        painter.setPen(QPen(QColor("#6b5d24"), max(1.0, side * 0.03)))
        painter.setBrush(QColor(231, 217, 152, 200))
        painter.drawRoundedRect(rect.adjusted(side * 0.30, side * 0.34, -side * 0.30, -side * 0.30), 3, 3)   # 石碑
        painter.drawRect(rect.adjusted(side * 0.18, side * 0.76, -side * 0.18, -side * 0.12))                # 基座
    elif terrain == "core":
        painter.setPen(QPen(QColor("#123f4d"), max(1.0, side * 0.03)))
        painter.setBrush(QColor(174, 233, 246, 215))
        painter.drawPolygon(_diamond(rect.center().x(), rect.top() + rect.height() * 0.62, side * 0.16, side * 0.22))
    elif terrain == "wall":
        painter.setPen(QPen(shade, 1.0))
        painter.setBrush(QColor(0, 0, 0, 60))
        for fx, fy, size in ((0.2, 0.3, 0.20), (0.56, 0.24, 0.16), (0.34, 0.62, 0.24), (0.7, 0.66, 0.15)):
            painter.drawEllipse(QRectF(left + side * fx, top + side * fy, side * size, side * size * 0.8))


def _diamond(cx: float, cy: float, half_w: float, half_h: float) -> QPolygonF:
    points = QPolygonF()
    for dx, dy in ((0.0, -half_h), (half_w, 0.0), (0.0, half_h), (-half_w, 0.0)):
        points.append(QPointF(cx + dx, cy + dy))
    return points
