"""主题：颜色、字体、样式表。

设计 06 §1：地形与阵营都用"图标 + 文字"区分，不只靠颜色。这里的颜色只是第二重线索。
色板按《战棋 UI 重构方案》§7 的令牌取值：外围沉稳（深色指挥界面），棋盘是一张可探索的地图，
蓝红两方与探索的金色、成功的绿色各自成色，不再靠明暗或灰度区分状态。
"""

from PyQt5.QtGui import QColor, QFont, QPalette

FONT_FAMILY = "Microsoft YaHei UI"
FONT_FALLBACK = "Segoe UI"
LOG_FONT_FAMILY = "Consolas"

# ---- 界面（《UI 优化方案》§7 的令牌）
BG = "#101923"             # 主背景
PANEL = "#192634"          # 面板
PANEL_ALT = "#14202c"      # 更深一层（输入区、日志底）
RAISED = "#243548"         # 悬浮 / 选中的底色
BORDER = "#32465a"         # 轻描边
TEXT = "#e8f0f5"           # 主文字
MUTED = "#99adbf"          # 次级文字
ACCENT = "#e9c46a"         # 探索、待确认、特殊目标（行动金）
GREEN = "#72d6a0"          # HP、成功、已清理
CORAL = "#ff8585"          # 攻击范围、风险
CYAN = "#62c6ff"           # 合法移动、部署

# ---- 阵营
BLUE = "#62c6ff"
RED = "#ff8585"
SIDE_COLOR = {0: BLUE, 1: RED, None: MUTED}

# ---- 地形（底色, 标注字）：低饱和的地图像一块一块铺开，纹理集中在中下部，中心留给棋子与标记
TERRAIN = {
    "plain": ("#45524d", ""),
    "grass": ("#3c5943", "草"),
    "high": ("#5c4c39", "台"),
    "water": ("#2d4a67", "水"),
    "bridge": ("#55432c", "桥"),
    "relic": ("#5f5433", "遗"),
    "core": ("#2e5563", "核"),
    "wall": ("#323a46", "壁"),
}
DARK_OVERLAY = QColor(10, 14, 20, 145)

# ---- 高亮：填充只做淡淡的底色，状态主要靠角框与描边（《UI 优化方案》§5：不用一个半透明色罩表达所有状态）
HIGHLIGHT = {
    "move": QColor(98, 198, 255, 40),       # 青色角框：合法移动
    "range": QColor(233, 196, 106, 40),     # 金色角框：探索 / 侦察
    "target": QColor(255, 133, 133, 52),    # 珊瑚色描边：攻击范围与目标
    "path": QColor(232, 240, 245, 150),     # 路径线
    "select": QColor(255, 255, 255, 210),   # 选中：外环
    "hover": QColor(255, 255, 255, 46),     # 悬停：细描边
    "deploy": QColor(98, 198, 255, 44),     # 蓝色角标：合法部署格
    "start": QColor(233, 196, 106, 46),     # 金色描边：部署的初始起点
}
#: 角框 / 描边的实色（填充色带透明度，画线要用实色）
OUTLINE = {"move": CYAN, "range": ACCENT, "target": CORAL, "deploy": CYAN, "hover": "#d7e3ec", "select": TEXT,
           "start": ACCENT}

# ---- 飘字
FLOAT_DAMAGE = "#ff8585"
FLOAT_HEAL = "#72d6a0"
FLOAT_INFO = "#FFE08A"
FLOAT_SHIELD = "#62c6ff"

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
                        (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, RAISED), (QPalette.ToolTipText, TEXT),
                        (QPalette.Highlight, "#2b4a6b"), (QPalette.HighlightedText, TEXT), (QPalette.Link, BLUE)):
        result.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        result.setColor(QPalette.Disabled, role, QColor("#6c7a93"))
    return result


def side_name(player) -> str:
    return {0: "蓝方", 1: "红方"}.get(player, "—")


def stylesheet(log_font_size: int = 10) -> str:
    """全局样式表（QSS）。按钮高 36–44、主要按钮 44–48，卡片圆角 8–12（《UI 优化方案》§7）。"""
    values = dict(BG=BG, PANEL=PANEL, PANEL_ALT=PANEL_ALT, RAISED=RAISED, BORDER=BORDER, TEXT=TEXT, MUTED=MUTED,
                  ACCENT=ACCENT, BLUE=BLUE, RED=RED, CHECKED="#2b4a6b", PRIMARY="#1f5d9c", PRIMARY_HOVER="#276fb8",
                  DISABLED_TEXT="#5f6e88", PRIMARY_DISABLED="#233246", HOVER_BORDER="#5a7396",
                  CHECK_BORDER="#7fa3cf")
    return """
QMainWindow, QDialog { background: %(BG)s; color: %(TEXT)s; }
QWidget { color: %(TEXT)s; font-family: "%(FONT)s", "%(FALLBACK)s"; font-size: 10pt; }
QFrame[panel="true"] { background: %(PANEL)s; border: 1px solid %(BORDER)s; border-radius: 10px; }
QLabel[muted="true"] { color: %(MUTED)s; }
QLabel[title="true"] { font-size: 20pt; font-weight: bold; color: %(ACCENT)s; }
QLabel[heading="true"] { font-size: 12pt; font-weight: bold; }
QLabel[small="true"] { font-size: 9pt; }
QLabel[bold="true"] { font-weight: bold; }
QPushButton { background: %(PANEL_ALT)s; border: 1px solid %(BORDER)s; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: %(RAISED)s; border-color: %(HOVER_BORDER)s; }
QPushButton:checked { background: %(CHECKED)s; border-color: %(CHECK_BORDER)s; font-weight: bold; }
QPushButton:disabled { color: %(DISABLED_TEXT)s; background: %(PANEL_ALT)s; border-color: %(BORDER)s; }
QPushButton[primary="true"] { background: %(PRIMARY)s; border-color: #4d8ccb; font-weight: bold; padding: 9px 18px; }
QPushButton[primary="true"]:hover { background: %(PRIMARY_HOVER)s; }
QPushButton[primary="true"]:disabled { background: %(PRIMARY_DISABLED)s; border-color: %(BORDER)s; }
QPushButton[danger="true"] { border-color: #b0555f; }
QPushButton[side="0"] { border-color: %(BLUE)s; }
QPushButton[side="1"] { border-color: %(RED)s; }
QListWidget, QTableWidget, QComboBox, QSpinBox, QPlainTextEdit {
    background: %(PANEL_ALT)s; border: 1px solid %(BORDER)s; border-radius: 8px; padding: 4px; }
QListWidget::item { border-radius: 6px; padding: 5px; margin: 1px 2px; }
QListWidget::item:selected { background: %(CHECKED)s; color: %(TEXT)s; }
QListWidget::item:hover { background: %(RAISED)s; }
QHeaderView::section { background: %(PANEL)s; border: none; padding: 4px; font-weight: bold; }
QTableCornerButton::section { background: %(PANEL)s; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: %(BORDER)s; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: %(BORDER)s; border-radius: 4px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QToolTip { background: %(RAISED)s; color: %(TEXT)s; border: 1px solid %(BORDER)s; padding: 4px; }
QSlider::groove:horizontal { height: 6px; background: %(BORDER)s; border-radius: 3px; }
QSlider::handle:horizontal { width: 14px; margin: -5px 0; background: %(ACCENT)s; border-radius: 7px; }
""" % dict(values, FONT=FONT_FAMILY, FALLBACK=FONT_FALLBACK)
