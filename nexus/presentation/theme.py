"""主题：颜色、字体、样式表。

设计 06 §1：地形与阵营都用"图标 + 文字"区分，不只靠颜色。这里的颜色只是第二重线索。
"""

from PyQt5.QtGui import QColor, QFont, QPalette

FONT_FAMILY = "Microsoft YaHei UI"
FONT_FALLBACK = "Segoe UI"
LOG_FONT_FAMILY = "Consolas"

# ---- 界面
BG = "#161c28"
PANEL = "#222c40"
PANEL_ALT = "#1b2333"
BORDER = "#3b4a66"
TEXT = "#e9eef7"
MUTED = "#9fb0cc"
ACCENT = "#f0c453"

# ---- 阵营
BLUE = "#4da3ff"
RED = "#ff6470"
SIDE_COLOR = {0: BLUE, 1: RED, None: MUTED}

# ---- 地形（底色, 标注字）
TERRAIN = {
    "plain": ("#b8aa8c", ""),
    "grass": ("#6ea85a", "草"),
    "high": ("#c08a52", "台"),
    "water": ("#3d78bd", "水"),
    "bridge": ("#9a6b3c", "桥"),
    "relic": ("#cdb967", "遗"),
    "core": ("#6fd3e6", "核"),
    "wall": ("#596070", "壁"),
}
DARK_OVERLAY = QColor(18, 22, 32, 175)

# ---- 高亮
HIGHLIGHT = {
    "move": QColor(120, 220, 150, 110),
    "range": QColor(240, 200, 90, 110),
    "target": QColor(255, 110, 110, 150),
    "path": QColor(255, 255, 255, 120),
    "select": QColor(255, 255, 255, 200),
    "hover": QColor(255, 255, 255, 70),
    "deploy": QColor(120, 200, 255, 120),
}

# ---- 飘字
FLOAT_DAMAGE = "#ff6b6b"
FLOAT_HEAL = "#7be38b"
FLOAT_INFO = "#ffe08a"
FLOAT_SHIELD = "#7cc4ff"

# ---- 异常标注（字, 颜色）
STATUS_TAG = {
    "burn": ("灼", "#ff8a3d"), "poison": ("毒", "#b56cf0"), "electrified": ("电", "#ffe14d"),
    "bind": ("缚", "#c9a46b"), "freeze": ("冻", "#8fe0ff"), "sleep": ("眠", "#b9c4d6"),
    "taunt": ("嘲", "#ff7ba9"), "weaken": ("虚", "#a6b0c3"), "mark": ("标", "#ffb020"),
    "leech": ("寄", "#8bd65a"), "protect": ("守", "#9fe3ff"),
}


def font(size: int = 10, bold: bool = False, family: str = FONT_FAMILY) -> QFont:
    """界面字体：像素字号，粗体可选。主字体找不到时由 app.py 登记的替代字体接管。"""
    result = QFont(family)
    result.setPixelSize(size)
    result.setBold(bold)
    return result


def palette() -> QPalette:
    """深色调色板：样式表没写到的地方（滚动区、下拉框、复选框……）也都是深色，不会冒出白底。"""
    result = QPalette()
    for role, color in ((QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, PANEL_ALT),
                        (QPalette.AlternateBase, PANEL), (QPalette.Text, TEXT), (QPalette.Button, PANEL_ALT),
                        (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, PANEL), (QPalette.ToolTipText, TEXT),
                        (QPalette.Highlight, "#34507f"), (QPalette.HighlightedText, TEXT), (QPalette.Link, BLUE)):
        result.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        result.setColor(QPalette.Disabled, role, QColor("#6c7a93"))
    return result


def side_name(player) -> str:
    return {0: "蓝方", 1: "红方"}.get(player, "—")


def stylesheet(log_font_size: int = 10) -> str:
    """全局样式表（QSS）。"""
    return """
QMainWindow, QDialog { background: %s; color: %s; }
QWidget { color: %s; font-family: "%s", "%s"; font-size: 10pt; }
QFrame[panel="true"] { background: %s; border: 1px solid %s; border-radius: 6px; }
QLabel[muted="true"] { color: %s; }
QLabel[title="true"] { font-size: 20pt; font-weight: bold; color: %s; }
QLabel[heading="true"] { font-size: 12pt; font-weight: bold; }
QLabel[small="true"] { font-size: 9pt; }
QLabel[bold="true"] { font-weight: bold; }
QPushButton { background: %s; border: 1px solid %s; border-radius: 5px; padding: 6px 14px; }
QPushButton:hover { background: #2f3d57; border-color: #6f86b3; }
QPushButton:checked { background: #34507f; border-color: #8fa9d6; font-weight: bold; }
QPushButton:disabled { color: #6c7a93; border-color: %s; }
QPushButton[primary="true"] { background: #2f5d9e; border-color: #5f93dc; font-weight: bold; }
QPushButton[primary="true"]:hover { background: #3b6fbf; }
QPushButton[danger="true"] { border-color: #b0555f; }
QPushButton[side="0"] { border-color: %s; }
QPushButton[side="1"] { border-color: %s; }
QListWidget, QTableWidget, QComboBox, QSpinBox, QPlainTextEdit {
    background: %s; border: 1px solid %s; border-radius: 4px; padding: 3px; }
QListWidget::item:selected { background: #34507f; color: %s; }
QHeaderView::section { background: %s; border: none; padding: 4px; font-weight: bold; }
QTableCornerButton::section { background: %s; border: none; }
QScrollBar:vertical { background: %s; width: 10px; }
QScrollBar::handle:vertical { background: %s; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QSlider::groove:horizontal { height: 6px; background: %s; border-radius: 3px; }
QSlider::handle:horizontal { width: 14px; margin: -5px 0; background: %s; border-radius: 7px; }
""" % (BG, TEXT, TEXT, FONT_FAMILY, FONT_FALLBACK, PANEL, BORDER, MUTED, ACCENT,
       PANEL_ALT, "#5b6c8c", BORDER, BLUE, RED, PANEL_ALT, BORDER, TEXT, PANEL_ALT, PANEL_ALT, PANEL_ALT, BORDER,
       BORDER, ACCENT)
