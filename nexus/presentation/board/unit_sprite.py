"""单位精灵的绘制（设计 06 §5）：底座区分阵营（蓝方圆座、红方菱形座，并带"蓝 / 红"小标签）、
上方精灵动图、下方 HP 条、EP 点与护盾数、左上角的异常标注。

- 己方休眠伙伴：半透明，标"休眠"
- 身份未知的可见敌人：灰色剪影 + 令牌（如 T1），不画真实精灵
"""

from typing import Optional

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF

from .. import theme
from ..assets import AssetStore
from ..view_model import UnitModel

SIDE_LABEL = {0: "蓝", 1: "红"}


def _hp_color(ratio: float) -> str:
    if ratio > 0.6:
        return "#58d68d"
    return "#f4d03f" if ratio > 0.3 else "#ec7063"


def draw_unit(painter: QPainter, rect: QRectF, unit: UnitModel, assets: AssetStore, frame: int,
              alpha: float = 1.0, selected: bool = False, shift: Optional[QPointF] = None) -> None:
    side = rect.width()
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setOpacity(alpha * (0.55 if unit.dormant else 1.0))
    base = rect.adjusted(side * 0.14, side * 0.52, -side * 0.14, -side * 0.20)
    if shift is not None:
        base.translate(shift)
    color = QColor(theme.SIDE_COLOR.get(unit.owner, theme.MUTED))
    painter.setPen(QPen(color.darker(150), 1.6))
    painter.setBrush(QColor(color.red(), color.green(), color.blue(), 170))
    if unit.owner == 1:
        painter.drawPolygon(_diamond(base.center().x(), base.center().y(), base.width() / 2.0, base.height() / 2.0))
    else:
        painter.drawEllipse(base)

    sprite_height = int(side * 0.60)
    frames = assets.frames(unit.species_id, sprite_height) if (unit.known and unit.species_id) else []
    if frames:
        pixmap = frames[frame % len(frames)]
        top = base.top() - sprite_height * 0.78
        painter.drawPixmap(QPointF(base.center().x() - pixmap.width() / 2.0, top), pixmap)
    else:
        painter.setPen(QPen(QColor("#3b4252"), 1.4))
        painter.setBrush(QColor("#8a94a6"))
        body = QRectF(base.center().x() - side * 0.17, base.top() - side * 0.30, side * 0.34, side * 0.30)
        painter.drawEllipse(body)
        painter.drawEllipse(QRectF(body.center().x() - side * 0.12, body.top() - side * 0.18, side * 0.24, side * 0.22))

    label_color = QColor(theme.SIDE_COLOR.get(unit.owner, theme.MUTED))
    painter.setPen(QPen(label_color))
    painter.setFont(theme.font(max(7, int(side * 0.17)), bold=True))
    painter.drawText(QRectF(base.left(), rect.bottom() - side * 0.21, base.width(), side * 0.16),
                     Qt.AlignBottom | Qt.AlignHCenter, unit.token or SIDE_LABEL.get(unit.owner, ""))

    if unit.max_hp > 0:
        ratio = max(0.0, min(1.0, unit.hp / float(unit.max_hp)))
        bar = QRectF(base.left(), rect.bottom() - side * 0.11, base.width(), side * 0.065)
        painter.setPen(QPen(QColor("#0b0f17"), 1.0))
        painter.setBrush(QColor("#0b0f17"))
        painter.drawRect(bar)
        painter.setBrush(QColor(_hp_color(ratio)))
        painter.setPen(Qt.NoPen)
        inner = bar.adjusted(1.0, 1.0, -1.0, -1.0)
        painter.drawRect(QRectF(inner.left(), inner.top(), inner.width() * ratio, inner.height()))

    painter.setPen(QPen(QColor("#ffe08a")))
    painter.setFont(theme.font(max(7, int(side * 0.17)), bold=True))
    top_right = QRectF(rect.right() - side * 0.40, rect.top() + side * 0.02, side * 0.36, side * 0.18)
    if unit.ep or unit.max_ep:
        pips = "".join("◆" if index < unit.ep else "◇" for index in range(min(unit.max_ep, 5)))
        painter.drawText(top_right, Qt.AlignTop | Qt.AlignRight, pips)
    if unit.shield:
        painter.setPen(QPen(QColor("#9fe3ff")))
        painter.drawText(top_right.translated(0, side * 0.18), Qt.AlignTop | Qt.AlignRight, "盾%d" % unit.shield)
    if unit.dormant:
        painter.setPen(QPen(QColor("#dfe7f5")))
        painter.drawText(top_right.translated(0, side * 0.36), Qt.AlignTop | Qt.AlignRight, "休眠")

    tags = [theme.STATUS_TAG.get(kind) for kind in unit.statuses if kind in theme.STATUS_TAG][:4]
    for index, tag in enumerate(tags):
        text, fill = tag
        box = QRectF(rect.left() + side * 0.03, rect.top() + side * (0.03 + 0.19 * index), side * 0.19, side * 0.18)
        painter.setPen(QPen(QColor("#0b0f17"), 1.0))
        painter.setBrush(QColor(fill))
        painter.drawRoundedRect(box, 2, 2)
        painter.setPen(QPen(QColor("#0b0f17")))
        painter.setFont(theme.font(max(7, int(side * 0.14)), bold=True))
        painter.drawText(box, Qt.AlignCenter, text)

    painter.setOpacity(alpha)
    if selected:
        # 选中：阵营色的外环加白色的四角——找得到自己的棋子，也知道是哪一方（《UI 优化方案》§5）
        ring = QColor(theme.SIDE_COLOR.get(unit.owner, theme.MUTED))
        painter.setPen(QPen(ring, 2.4))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(2.0, 2.0, -2.0, -2.0), 5, 5)
        side_length = rect.width() * 0.16
        painter.setPen(QPen(QColor(theme.OUTLINE["select"]), 2.0, Qt.SolidLine, Qt.FlatCap))
        for cx, cy, dx, dy in ((rect.left() + 2, rect.top() + 2, 1, 1), (rect.right() - 2, rect.top() + 2, -1, 1),
                               (rect.left() + 2, rect.bottom() - 2, 1, -1), (rect.right() - 2, rect.bottom() - 2, -1, -1)):
            painter.drawLine(QPointF(cx, cy), QPointF(cx + dx * side_length, cy))
            painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * side_length))
    painter.restore()


def draw_ghost(painter: QPainter, rect: QRectF, text: str, color: str = "#e9eef7") -> None:
    """最后已知位置（或全图调试里标出的隐藏单位）：虚线轮廓加名字，不画实体。"""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(QPen(QColor(color), 1.6, Qt.DashLine))
    painter.setBrush(QColor(233, 238, 247, 26))
    painter.drawEllipse(rect.adjusted(rect.width() * 0.2, rect.height() * 0.2, -rect.width() * 0.2,
                                      -rect.height() * 0.2))
    painter.setPen(QPen(QColor(color)))
    painter.setFont(theme.font(max(7, int(rect.width() * 0.16))))
    painter.drawText(rect.adjusted(0, rect.height() * 0.48, 0, 0), Qt.AlignHCenter | Qt.AlignTop, text)
    painter.restore()


def _diamond(cx: float, cy: float, half_w: float, half_h: float) -> QPolygonF:
    points = QPolygonF()
    for dx, dy in ((0.0, -half_h), (half_w, 0.0), (0.0, half_h), (-half_w, 0.0)):
        points.append(QPointF(cx + dx, cy + dy))
    return points
