"""棋盘格的绘制（设计 06 §5）：地形底图 → 局部场地 → 控制 → 暗格遮罩与情报标记。

全部程序化绘制，不依赖贴图。地形除了颜色还各带一个标注字（草 / 台 / 水 / 桥 / 遗 / 核 / 壁），
阵营靠控制环的颜色加"蓝 / 红"文字区分——不只靠颜色。
"""

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF

from .. import theme
from ..view_model import TileModel

#: 场地（颜色, 标注字）
FIELD_STYLE = {
    "fire": ("#ff7a3d", "火"), "wet": ("#5aa9ff", "湿"), "grass": ("#8fdc74", "草"),
    "smoke": ("#c3c9d6", "烟"), "ice": ("#bfefff", "冰"),
}


def draw_tile(painter: QPainter, rect: QRectF, tile: TileModel, glyphs: bool = True) -> None:
    base, label = theme.TERRAIN.get(tile.terrain, theme.TERRAIN["plain"])
    side = rect.width()
    painter.fillRect(rect, QColor(base))
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    _texture(painter, rect, tile.terrain, side)
    if tile.field:
        color, mark = FIELD_STYLE.get(str(tile.field["kind"]), ("#ffffff", ""))
        painter.setOpacity(0.38)
        painter.fillRect(rect, QColor(color))
        painter.setOpacity(1.0)
        if glyphs and mark:
            painter.setPen(QPen(QColor("#10202c")))
            painter.setFont(theme.font(max(8, int(side * 0.22))))
            painter.drawText(rect.adjusted(3, 2, -3, -2), Qt.AlignTop | Qt.AlignLeft, mark)
    painter.restore()
    if tile.owner is not None and tile.terrain in ("relic", "core"):
        painter.setPen(QPen(QColor(theme.SIDE_COLOR.get(tile.owner, theme.MUTED)), max(2.0, side * 0.06)))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(1.5, 1.5, -1.5, -1.5))
    if tile.dark:
        painter.fillRect(rect, theme.DARK_OVERLAY)
        if glyphs:
            painter.setFont(theme.font(max(9, int(side * 0.34)), bold=True))
            _outline_text(painter, rect, tile.glyph or "?")
    painter.setPen(QPen(QColor(0, 0, 0, 46)))
    painter.drawLine(rect.bottomLeft(), rect.bottomRight())
    painter.drawLine(rect.topRight(), rect.bottomRight())
    if glyphs and label:
        painter.setPen(QPen(QColor(20, 24, 32, 170)))
        painter.setFont(theme.font(max(7, int(side * 0.19)), bold=True))
        painter.drawText(rect.adjusted(0, 0, -side * 0.05, -side * 0.03), Qt.AlignBottom | Qt.AlignRight, label)


def _outline_text(painter: QPainter, rect: QRectF, text: str) -> None:
    """带深色描边的字：草丛、水面这些有纹理的暗格上，白字不加描边会和纹理糊在一起。"""
    painter.setBrush(Qt.NoBrush)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        painter.setPen(QPen(QColor("#0b0f17")))
        painter.drawText(rect.translated(dx, dy), Qt.AlignCenter, text)
    painter.setPen(QPen(QColor("#f4f7fd")))
    painter.drawText(rect, Qt.AlignCenter, text)


def _texture(painter: QPainter, rect: QRectF, terrain: str, side: float) -> None:
    """地形纹理：平地点、草丛草簇、高台台阶、水域波纹、桥木板、遗迹石柱、核心晶体、岩壁碎石。"""
    shade = QColor(0, 0, 0, 38)
    light = QColor(255, 255, 255, 46)
    left, top, right = rect.x(), rect.y(), rect.right()
    painter.setBrush(Qt.NoBrush)
    if terrain == "plain":
        painter.setPen(QPen(light, 1.2))
        for fx, fy in ((0.22, 0.30), (0.62, 0.22), (0.40, 0.66), (0.80, 0.58)):
            x, y = left + rect.width() * fx, top + rect.height() * fy
            painter.drawLine(QPointF(x, y), QPointF(x + side * 0.08, y))
    elif terrain == "grass":
        painter.setPen(QPen(QColor("#2f6b2c"), max(1.2, side * 0.03)))
        for fx in (0.18, 0.38, 0.58, 0.78):
            x, y = left + rect.width() * fx, top + rect.height() * 0.42
            height = side * 0.22
            painter.drawLine(QPointF(x, y + height), QPointF(x, y))
            painter.drawLine(QPointF(x, y + height * 0.55), QPointF(x - side * 0.07, y + height * 0.15))
            painter.drawLine(QPointF(x, y + height * 0.4), QPointF(x + side * 0.07, y))
    elif terrain == "high":
        painter.setPen(QPen(shade, max(1.0, side * 0.03)))
        for inset in (0.12, 0.26):
            painter.drawRect(rect.adjusted(side * inset, side * (inset + 0.08), -side * inset, -side * inset))
    elif terrain == "water":
        painter.setPen(QPen(light, max(1.2, side * 0.03)))
        for fy in (0.28, 0.58, 0.82):
            y = top + rect.height() * fy
            painter.drawLine(QPointF(left + side * 0.08, y), QPointF(left + side * 0.42, y))
            painter.drawLine(QPointF(left + side * 0.54, y + side * 0.03), QPointF(right - side * 0.08, y + side * 0.03))
    elif terrain == "bridge":
        painter.setPen(QPen(QColor("#5e3d1e"), max(1.0, side * 0.03)))
        for fy in (0.2, 0.4, 0.6, 0.8):
            y = top + rect.height() * fy
            painter.drawLine(QPointF(left + side * 0.06, y), QPointF(right - side * 0.06, y))
        painter.setPen(QPen(QColor("#e0b47c"), max(1.0, side * 0.02)))
        painter.drawRect(rect.adjusted(side * 0.05, side * 0.05, -side * 0.05, -side * 0.05))
    elif terrain == "relic":
        painter.setPen(QPen(QColor("#6b5a1c"), max(1.0, side * 0.03)))
        painter.setBrush(QColor("#efe3a0"))
        painter.drawRoundedRect(rect.adjusted(side * 0.30, side * 0.20, -side * 0.30, -side * 0.44), 3, 3)   # 石柱
        painter.drawRect(rect.adjusted(side * 0.18, side * 0.56, -side * 0.18, -side * 0.38))                # 基座
    elif terrain == "core":
        painter.setPen(QPen(QColor("#145263"), max(1.0, side * 0.03)))
        painter.setBrush(QColor("#bff2fb"))
        painter.drawPolygon(_diamond(rect.center().x(), rect.center().y(), side * 0.20, side * 0.32))        # 晶体
    elif terrain == "wall":
        painter.setPen(QPen(shade, 1.0))
        painter.setBrush(QColor(0, 0, 0, 50))
        for fx, fy, size in ((0.2, 0.24, 0.22), (0.56, 0.2, 0.18), (0.34, 0.58, 0.26), (0.7, 0.62, 0.16)):
            painter.drawEllipse(QRectF(left + side * fx, top + side * fy, side * size, side * size * 0.8))


def _diamond(cx: float, cy: float, half_w: float, half_h: float) -> QPolygonF:
    points = QPolygonF()
    for dx, dy in ((0.0, -half_h), (half_w, 0.0), (0.0, half_h), (-half_w, 0.0)):
        points.append(QPointF(cx + dx, cy + dy))
    return points
