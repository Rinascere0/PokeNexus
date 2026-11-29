"""M4 界面部件：主题样式表、界面包里的每个模块都能导入、强化 / 裂隙选择框、情报手册、滚动区。"""

import importlib
import pkgutil
import unittest

from PyQt5.QtCore import QRect, Qt, QTimer, qInstallMessageHandler
from PyQt5.QtWidgets import QCheckBox, QDialog, QPushButton, QVBoxLayout, QWidget

from nexus import presentation
from nexus.ai.rule_agent import RuleAgent
from nexus.core.actions import ActionKind, CommandOption, GameAction
from nexus.presentation import events, handbook_text, theme
from nexus.presentation import view_model as vm
from nexus.presentation.board.tile_painter import FIELD_STYLE
from nexus.presentation.panels import Scroller, label
from nexus.presentation.panels.handbook_view import (HandbookView, board_legend, legend_groups, legend_lines,
                                                     map_terrains)
from nexus.presentation.screens.choice_dialogs import AugmentDialog, choose_augment, is_skip, units_of
from tests import ui_secrecy
from tests.acceptance.test_m4_app import SCRIPT
from tests.acceptance.test_ui_model import decisions, first_state
from tests.helpers import CuriousAgent, registry
from tests.ui_helpers import APP, modal, spin, widget_texts


class TestTheme(unittest.TestCase):
    def test_the_stylesheet_is_well_formed_and_qt_accepts_it(self):
        css = theme.stylesheet()
        self.assertEqual(css.count("{"), css.count("}"))
        self.assertNotIn("{{", css)                       # 模板用 % 格式化：花括号不转义，写成 {{ 整份样式表就都失效
        self.assertNotIn("%s", css)                       # 占位符都填上了
        for selector in ("QPushButton[primary=", "QPushButton:checked", "QHeaderView::section", "QScrollBar::handle:vertical",
                         "QComboBox", "QTableWidget", "QLabel[title=", "QLabel[small=", "QLabel[bold="):
            self.assertIn(selector, css)
        messages = []
        previous = qInstallMessageHandler(lambda _kind, _context, text: messages.append(text))
        try:
            APP.setStyleSheet(css)
            APP.processEvents()
        finally:
            qInstallMessageHandler(previous)
        self.assertEqual([text for text in messages if "stylesheet" in text.lower()], [])

    def test_the_palette_is_dark_so_no_widget_turns_up_white(self):
        palette = theme.palette()
        self.assertEqual((palette.color(palette.Window).name(), palette.color(palette.Base).name()),
                         (theme.BG, theme.PANEL_ALT))
        self.assertEqual(palette.color(palette.Text).name(), theme.TEXT)
        self.assertEqual(theme.font(12, bold=True).pixelSize(), 12)


class TestPresentationPackage(unittest.TestCase):
    def test_every_module_in_the_presentation_package_imports(self):
        names = sorted(module.name for module in pkgutil.walk_packages(presentation.__path__, "nexus.presentation."))
        self.assertGreaterEqual(len(names), 30)
        for name in names:
            importlib.import_module(name)
        for name in ("app", "main_window", "targeting", "battle_text", "result_text", "view_model", "settings",
                     "handbook_text", "panels.handbook_view"):
            self.assertIn("nexus.presentation." + name, names)


def option(*choice_ids):
    return CommandOption(GameAction(0, 0, ActionKind.CHOOSE, route="augment", choice_ids=list(choice_ids)))


LONE = {"id": "lone_monarch", "name": "孤高王者", "tier": "advanced", "designate": 1, "desc": "指定一只单位"}
ECHO = {"id": "final_resonance", "name": "最终共鸣", "tier": "final", "designate": 2, "desc": "指定两只单位"}
UNITS = {1: "皮卡丘", 2: "杰尼龟", 3: "小火龙"}
OPTIONS = [option("lone_monarch", "unit:1"), option("lone_monarch", "unit:2"),
           option("final_resonance", "unit:1", "unit:2"), option("final_resonance", "unit:1", "unit:3")]


class TestScroller(unittest.TestCase):
    def test_the_content_is_laid_out_for_the_size_the_scroll_area_gave_it(self):
        """滚动区重新量内容（文字会换行时高度随宽度变）会直接改内容控件的尺寸；控件还没显示出来时这样的改动
        不发 Resize 事件，内容的布局就停在旧的尺寸上——结算屏的四张表就这样叠到过一起。
        把布局弄成过时的样子，再让滚动区重新量一遍：必须恢复成与控件的尺寸一致。"""
        host = QWidget()
        box = QVBoxLayout(host)
        box.setContentsMargins(0, 0, 0, 0)
        scroller = Scroller("stale_scroll")
        inner = scroller.widget()
        for index in range(8):
            scroller.box.addWidget(label("第 %d 行：一段会自动换行的文字，宽度变了行数就变" % index, wrap=True))
        box.addWidget(scroller)
        host.resize(300, 240)
        host.show()
        try:
            spin(0.2)
            layout = inner.layout()
            self.assertEqual(layout.geometry(), inner.rect())
            self.assertGreater(scroller.verticalScrollBar().maximum(), 0)           # 内容比视口高：确实在滚动
            layout.setGeometry(QRect(0, 0, inner.width() - 40, inner.height() + 30))   # 过时：还按旧的尺寸在排
            self.assertNotEqual(layout.geometry(), inner.rect())
            scroller.refit()
            spin(0.2)
            self.assertEqual(layout.geometry(), inner.rect())
        finally:
            host.close()
            spin()


class TestAugmentDialog(unittest.TestCase):
    def setUp(self):
        self.dialog = AugmentDialog("第 5 轮强化：三选一", [LONE, ECHO], OPTIONS, UNITS)
        self.dialog.show()
        spin()

    def tearDown(self):
        self.dialog.hide()
        self.dialog.setParent(None)
        self.dialog.deleteLater()
        spin()

    def _tick(self, unit_id):
        self.dialog.findChild(QCheckBox, "augment_unit_%d" % unit_id).click()

    def test_rows_follow_the_candidates_and_the_first_one_is_selected(self):
        self.assertEqual([candidate["id"] for candidate in self.dialog.candidates], ["lone_monarch", "final_resonance"])
        self.assertEqual(self.dialog.candidate(), LONE)
        texts = "\n".join(widget_texts(self.dialog))
        for expected in ("孤高王者", "高级", "指定一只单位", "皮卡丘", "杰尼龟", "选择"):
            self.assertIn(expected, texts)
        self.assertNotIn("小火龙", texts)                                     # 能指定孤高王者的只有 1、2 两只
        self.assertEqual([check.objectName() for check in self.dialog.findChildren(QCheckBox)],
                         ["augment_unit_1", "augment_unit_2"])

    def test_a_mandatory_choice_cannot_be_confirmed_or_closed_until_enough_units_are_ticked(self):
        self.assertIsNone(self.dialog.findChild(QPushButton, "augment_skip"))      # 第 2 / 5 / 8 轮的三选一必须选
        self.dialog.accept()
        self.assertTrue(self.dialog.isVisible())                                    # 一只单位都没勾：关不掉
        self.dialog.reject()
        self.assertTrue(self.dialog.isVisible())                                    # Esc / 关窗也不行
        self.assertIsNone(self.dialog.chosen)
        self._tick(1)
        self.assertIs(self.dialog.selected(), OPTIONS[0])
        events.click(self.dialog.rows[0], self.dialog.rows[0].rect().center())     # 再点一次已选中的候选 = 确定
        self.assertFalse(self.dialog.isVisible())
        self.assertIs(self.dialog.chosen, OPTIONS[0])
        self.assertEqual(units_of(self.dialog.chosen), [1])

    def test_switching_candidates_replaces_the_units_and_limits_how_many_can_be_ticked(self):
        events.key(self.dialog, Qt.Key_Down)
        self.assertEqual(self.dialog.candidate(), ECHO)
        self.assertIn("需要指定 2 只", self.dialog.note.text())
        self._tick(1)
        self._tick(2)
        self._tick(3)                                                               # 勾满了：其余的变灰，点不动
        self.assertEqual(self.dialog.checked(), [1, 2])
        self.assertIs(self.dialog.selected(), OPTIONS[2])
        events.key(self.dialog, Qt.Key_Up)
        self.assertEqual((self.dialog.candidate(), self.dialog.checked()), (LONE, []))


class TestRiftDialog(unittest.TestCase):
    def setUp(self):
        self.skip = option("skip")
        self.dialog = AugmentDialog("发现裂隙：选一个强化，或者放弃", [LONE], OPTIONS[:2] + [self.skip], UNITS)
        self.dialog.show()
        spin()

    def tearDown(self):
        self.dialog.hide()
        self.dialog.setParent(None)
        self.dialog.deleteLater()
        spin()

    def test_a_rift_can_be_abandoned_by_the_button_or_by_escape(self):
        self.assertTrue(is_skip(self.skip))
        self.dialog.findChild(QPushButton, "augment_skip").click()
        self.assertEqual((self.dialog.isVisible(), self.dialog.result(), self.dialog.chosen), (False, QDialog.Rejected, self.skip))
        self.dialog.show()
        spin()
        events.key(self.dialog, Qt.Key_Escape)
        self.assertEqual((self.dialog.isVisible(), self.dialog.chosen), (False, self.skip))


class TestDialogLifetime(unittest.TestCase):
    def test_the_dialog_is_destroyed_once_it_has_been_answered(self):
        """用过的选择框里是某一位玩家的私有信息：关掉之后不能留在窗口的控件树里。"""
        parent = QWidget()
        parent.show()
        answered = []

        def answer():
            dialog = modal()
            answered.append(dialog is not None)
            dialog.select_row(0)
            dialog.findChild(QCheckBox, "augment_unit_2").click()
            dialog.accept()

        QTimer.singleShot(30, answer)
        chosen = choose_augment("发现裂隙", [LONE], OPTIONS[:2], UNITS, parent)
        spin()
        self.assertEqual((answered, units_of(chosen)), ([True], [2]))
        self.assertEqual(parent.findChildren(QDialog), [])
        self.assertIsNone(modal())
        parent.close()


class TestHandbook(unittest.TestCase):
    """情报手册（规格书 §13）：棋盘图例、这位玩家自己的情报概况、公开的规则说明。"""

    def test_every_mark_the_board_can_draw_is_explained(self):
        """地形、线索、类别、场地、异常的标注字，加上暗格的"?"：情报手册里都有解释；
        棋盘正下方那一行简短图例管的是暗格里会出现的标记与地形。"""
        drawn = {"?"}
        drawn.update(style[1] for style in theme.TERRAIN.values())
        drawn.update(vm.CLUE_GLYPH.values())
        drawn.update(vm.KIND_GLYPH.values())
        drawn.update(style[1] for style in FIELD_STYLE.values())
        drawn.update(tag[0] for tag in theme.STATUS_TAG.values())
        drawn.discard("")
        handbook, board = "\n".join(legend_lines()), board_legend(map_terrains(registry()))
        for mark in sorted(drawn):
            self.assertIn("%s " % mark, handbook, "棋盘上会画出标记「%s」，情报手册里没有解释" % mark)
        on_board = set(vm.CLUE_GLYPH.values()) | set(vm.KIND_GLYPH.values()) | {"?"}
        on_board.update(theme.TERRAIN[name][1] for name in map_terrains(registry()))
        for mark in sorted(on_board):
            self.assertIn("%s " % mark, board, "棋盘下方的图例里没有「%s」" % mark)

    def test_each_mark_is_paired_with_its_rulebook_name(self):
        groups = dict(legend_groups())
        self.assertEqual(list(groups), ["线索", "已识别", "地形", "场地", "异常"])
        self.assertEqual(groups["线索"], [("生", "生命反应"), ("能", "能量反应"), ("电", "电磁反应"), ("物", "物资"),
                                   ("无", "无反应")])
        self.assertEqual(groups["已识别"], [("物", "道具"), ("片", "成长资源"), ("隙", "裂隙"), ("危", "危险"), ("空", "空格")])
        self.assertEqual(groups["地形"], [("草", "草丛"), ("台", "高台"), ("水", "水域"), ("桥", "桥梁"), ("遗", "遗迹"),
                                  ("核", "核心"), ("壁", "岩壁")])
        self.assertEqual(groups["场地"], [("火", "火焰"), ("湿", "潮湿"), ("草", "草场"), ("烟", "烟雾"), ("冰", "冰面")])
        self.assertEqual(groups["异常"], [("灼", "灼烧"), ("毒", "中毒"), ("电", "感电"), ("缚", "束缚"), ("冻", "冰冻"),
                                  ("眠", "睡眠"), ("嘲", "挑衅"), ("虚", "虚弱"), ("标", "标记"), ("寄", "寄生"),
                                  ("守", "守住")])
        self.assertEqual(board_legend({"grass", "water"}),                      # 固定两行：不让"危 险"被拆到两行上
                         "? 未知暗格　线索：生 生命反应 · 能 能量反应 · 电 电磁反应 · 物 物资 · 无 无反应\n"
                         "已识别：物 道具 · 片 成长资源 · 隙 裂隙 · 危 危险 · 空 空格　地形：草 草丛 · 水 水域")
        standard = board_legend(map_terrains(registry()))
        self.assertTrue("壁" in "\n".join(legend_lines()) and "壁" not in standard)   # 标准地图没有岩壁：图例不列，手册里有

    def test_the_name_tables_match_the_drawing_tables(self):
        """名称表（给人看的中文）与绘制表（标注字）说的是同一批东西，少一个都会让图例漏项。"""
        self.assertEqual(set(vm.STATUS_NAMES), set(theme.STATUS_TAG))
        self.assertEqual(set(vm.TERRAIN_NAMES), set(theme.TERRAIN))
        self.assertEqual(set(vm.FIELD_NAMES), set(FIELD_STYLE))
        self.assertEqual((set(vm.CLUE_TEXT), set(vm.KIND_TEXT)), (set(vm.CLUE_GLYPH), set(vm.KIND_GLYPH)))

    def test_only_the_private_line_follows_the_view_and_clear_forgets_it(self):
        handbook = HandbookView(registry().ruleset)
        pristine = widget_texts(handbook)
        self.assertEqual(handbook.summary.text(), "")
        view = first_state(5, lambda v: v["meta"]["phase"] == "ACTION")[1]
        handbook.show_view(view)
        self.assertEqual(handbook.summary.text(), handbook_text.intel_summary(view))
        self.assertIn("未知 63", handbook.summary.text())
        self.assertEqual([text for text in widget_texts(handbook) if text not in pristine], [handbook.summary.text()])
        handbook.clear()
        self.assertEqual(widget_texts(handbook), pristine)                   # "你的情报"没了；公开的规则说明原样

    def test_the_text_fits_the_column_and_the_rest_can_be_scrolled_to(self):
        handbook = HandbookView(registry().ruleset)
        handbook.show()
        spin(0.2)
        self.assertEqual(handbook.width(), 360)
        self.assertEqual(handbook.scroller.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        self.assertEqual(handbook.scroller.horizontalScrollBar().maximum(), 0)    # 文字自动换行：不用横向滚动
        self.assertGreater(handbook.scroller.verticalScrollBar().maximum(), 300)  # 内容比视口长得多：纵向滚动
        handbook.close()
        spin()

    def test_nothing_that_belongs_to_a_player_is_ever_written_in_the_handbook(self):
        """图例与规则说明是公开的固定文字：两局对局的前 4 轮里，任何一位玩家的私有信息
        （手牌名、暗牌、摆在他面前的强化候选）都不在其中。"""
        public = "\n".join(legend_lines() + handbook_text.board_rules_lines(registry().ruleset)
                           + [board_legend(map_terrains(registry()))] + [
            line for _title, lines in handbook_text.reference_sections(registry().ruleset) for line in lines])
        for seed, script, factory in ((5, SCRIPT, RuleAgent), (24, CuriousAgent(), CuriousAgent)):
            for controller, _view, _options in decisions(seed, script=script, factory=factory,
                                                         stop=lambda c: c.engine.state.round > 4):
                for player in (0, 1):
                    theirs = ui_secrecy.private_strings(controller.engine.view_for(player))
                    self.assertEqual([name for name in theirs
                                      if name in public and name not in ui_secrecy.static_vocabulary()], [])


if __name__ == "__main__":
    unittest.main()
