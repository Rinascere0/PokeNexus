"""M4 主窗口：存档 / 读档、关窗口、设置与开发菜单、观战、测试场景，以及窗口最小时各屏的控件没有被挤坏。"""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from itertools import combinations
from pathlib import Path
from typing import List

from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QLineEdit, QListWidget, QMessageBox, QPushButton,
                             QRadioButton, QScrollArea, QSpinBox, QTableWidget, QWidget)

from nexus.app import replay_service, save_service
from nexus.app.match_controller import ControllerState as S
from nexus.presentation import events
from nexus.presentation import settings as settings_module
from nexus.presentation.board.board_view import BoardView
from nexus.presentation.screens.choice_dialogs import AugmentDialog
from nexus.presentation.screens.dialogs import LoadSaveDialog, NewGameDialog, SettingsDialog
from nexus.presentation.settings import Settings
from tests.acceptance.test_m4_app import ROOT, play
from tests.acceptance.test_ui_battle import snapshots
from tests.acceptance.test_ui_screens import deploy_state, draft_states
from tests.helpers import registry
from tests.ui_helpers import APP, SLOW, UiBot, arm_dialog, make_window, press, spin, wait_until, widget_texts

HOTSEAT = {"ai_players": [], "intercept": [True, True], "seed": 5, "audience": None, "scenario": 0}


class WindowCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.window = make_window(self.folder.name)

    def tearDown(self):
        self.window.close()
        spin()
        self.folder.cleanup()

    def path(self, name) -> Path:
        return Path(self.folder.name) / name

    def saves(self) -> List[str]:
        return sorted(entry["name"] for entry in save_service.list_saves(self.window.save_dir))

    def play_until(self, predicate, limit=400):
        bot = UiBot(self.window)
        for _step in range(limit):
            if predicate(self.window.controller) or not bot.step():
                return bot
        raise AssertionError("界面脚本在 %d 步内没有走到要找的局面（状态 %s）" % (limit, self.window.controller.state))


class TestSaveAndContinue(WindowCase):
    def test_save_from_the_battle_screen_then_continue_from_the_menu(self):
        window = self.window
        self.assertFalse(window.menu.buttons["load"].isEnabled())
        window.start(HOTSEAT)
        self.play_until(lambda c: c.state == S.ACTING and c.engine.state.phase.name == "ACTION" and c.engine.state.round >= 2)
        controller = window.controller
        before = (controller.engine.state_hash(), controller.settings())
        press(window.battle.save)                                        # 对局屏上的"保存"
        spin()
        self.assertEqual(len(self.saves()), 1)
        self.assertIn("不是防作弊机制", window.statusBar().currentMessage())
        window.to_menu()                                                 # 回主菜单："继续对局"可以点了
        spin()
        self.assertIs(window.current_screen(), window.menu)
        self.assertTrue(window.menu.buttons["load"].isEnabled())
        listed = []
        arm_dialog(lambda dialog: listed.extend(dialog.listing.item(i).text() for i in range(dialog.listing.count())))
        press(window.menu.buttons["load"])
        spin()
        self.assertEqual(len(listed), 1)
        self.assertIn("第 %d 轮" % controller.engine.state.round, listed[0])   # 列表里写的是第几轮、什么模式……
        for shown in listed + widget_texts(window):
            self.assertNotIn("_%d" % before[1]["seed"], shown)              # ……不写文件名：文件名里带着 seed
        self.assertEqual((controller.engine.state_hash(), controller.settings(), controller.state),
                         before + (S.HANDOFF,))                              # 接着下：局面与设置原样；热座先交接
        self.assertTrue(window.overlay.isVisible())                          # 确认交接之前不加载对局屏
        self.assertIs(window.current_screen(), window.menu)
        events.key(window.overlay.button, Qt.Key_Space)
        spin()
        self.assertIs(window.current_screen(), window.battle)
        self.play_until(lambda c: c.state == S.FINISHED)                    # 接着下，能下完
        self.assertIs(window.current_screen(), window.result)

    def test_a_damaged_save_is_refused_with_a_reason_and_the_window_stays_as_it_was(self):
        window = self.window
        window.start(HOTSEAT)
        self.play_until(lambda c: c.state == S.ACTING and c.engine.state.phase.name == "ACTION")
        controller = window.controller
        (self.path("saves")).mkdir()
        (self.path("saves") / "broken.json").write_text("{", encoding="utf-8")
        window.to_menu()
        spin()
        shown = []
        arm_dialog(lambda dialog: shown.append((dialog.listing.item(0).text(), dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())),
                   accept=False)
        press(window.menu.buttons["load"])
        spin()
        self.assertEqual(len(shown), 1)
        self.assertIn("无法读取", shown[0][0])
        self.assertFalse(shown[0][1])                                    # 选到坏文件："载入"不能点
        self.assertIs(window.current_screen(), window.menu)
        window.start(HOTSEAT)
        self.play_until(lambda c: c.state == S.ACTING and c.engine.state.phase.name == "ACTION")
        again = (controller.state, controller.engine.state_hash(), len(controller.records), len(window.notices))
        self.assertFalse(window.load_game(self.path("saves") / "broken.json"))
        self.assertEqual(window.notices[again[3]:], [shown[0][0].split("无法读取：")[-1].strip()])   # 提示的正是读不了的原因
        self.assertEqual((controller.state, controller.engine.state_hash(), len(controller.records), window.current_screen()),
                         (again[0], again[1], again[2], window.battle))                          # 当前这一局原样不动


class TestClosingTheWindow(WindowCase):
    def test_closing_mid_game_asks_first_and_does_what_you_answer(self):
        window = self.window
        answers = [QMessageBox.Cancel, QMessageBox.Save, QMessageBox.Discard]
        window.ask = lambda *args, **kwargs: answers.pop(0) if answers else QMessageBox.Discard  # type: ignore[assignment]
        acting = lambda c: c.state == S.ACTING and c.engine.state.phase.name == "ACTION"        # noqa: E731
        window.start(HOTSEAT)
        self.play_until(acting)
        window.close()                                       # "取消"：窗口还在，对局没动
        spin()
        self.assertEqual((window.isVisible(), window.controller.state, self.saves()), (True, S.ACTING, []))
        window.close()                                       # "保存"：存一份再关
        spin()
        self.assertEqual((window.isVisible(), len(self.saves())), (False, 1))
        window.show()
        spin()
        window.to_menu()
        window.start(HOTSEAT)
        self.play_until(acting)
        window.close()                                       # "不保存"：直接关，不多出存档
        spin()
        self.assertEqual((window.isVisible(), len(self.saves())), (False, 1))


    def test_nothing_is_asked_when_there_is_no_game_or_it_is_over(self):
        window = self.window
        window.ask = lambda *args, **kwargs: self.fail("没有在对局中，不该问要不要保存")  # type: ignore[assignment]
        window.close()
        spin()
        self.assertFalse(window.isVisible())
        window.show()
        window.start(dict(HOTSEAT, ai_players=[0, 1], audience=0))
        self.assertTrue(wait_until(lambda: window.controller.state == S.FINISHED, limit=60))
        window.close()
        spin()
        self.assertFalse(window.isVisible())


class TestSettingsAndDeveloperMenu(WindowCase):
    def setUp(self):
        super().setUp()
        self.original = settings_module.SETTINGS_FILE
        settings_module.SETTINGS_FILE = self.path("settings.json")          # 别写到真正的 saves/settings.json 里

    def tearDown(self):
        settings_module.SETTINGS_FILE = self.original
        super().tearDown()

    def open_settings(self, setup) -> None:
        arm_dialog(setup)
        press(self.window.menu.buttons["settings"])
        spin()

    def test_what_the_dialog_changes_is_applied_and_remembered(self):
        window = self.window
        self.open_settings(lambda d: (d.developer.setChecked(True), d.fast_handoff.setChecked(True),
                                      d.log_size.setValue(13), d.animations.setChecked(False)))
        settings = window.settings
        self.assertEqual((settings.developer_menu, settings.fast_handoff, settings.log_font_size, settings.animations),
                         (True, True, 13, False))
        self.assertEqual((window.controller.developer, window.controller.fast_handoff, window.battle.animator.enabled,
                          window.battle.log.font().pixelSize()), (True, True, False, 13 + 6))
        self.assertEqual(Settings.load().to_dict(), settings.to_dict())      # 写进了 saves/settings.json，下次开窗还在
        self.assertFalse(window.battle.export.isHidden() or window.battle.debug.isHidden())

    def test_developer_mode_shows_the_seed_and_the_whole_map_and_turning_it_off_hides_them_again(self):
        window = self.window
        self.open_settings(lambda d: d.developer.setChecked(True))
        window.start(HOTSEAT)
        self.play_until(lambda c: c.state == S.ACTING and c.engine.state.phase.name == "ACTION")
        battle = window.battle
        self.assertIn("seed 5", window.windowTitle())
        self.assertEqual(battle.board.debug_labels, {})                       # 控件在，但没勾上：板面还是玩家视角
        battle.debug.setChecked(True)
        spin()
        self.assertTrue(battle.board.debug_labels)                            # 勾上"全图调试"：暗格里的真实内容标出来
        self.assertTrue(window.controller.debug_view()["meta"]["omniscient"])
        battle.debug.setChecked(False)
        spin()
        self.assertEqual((battle.board.debug_labels, battle.board.debug_units), ({}, []))
        self.open_settings(lambda d: d.developer.setChecked(False))
        self.assertEqual((battle.export.isHidden(), battle.debug.isHidden(), window.controller.developer,
                          battle.board.debug_labels), (True, True, False, {}))
        self.assertNotIn("seed", window.windowTitle())
        with self.assertRaises(RuntimeError):
            window.controller.debug_view()

    def test_in_developer_mode_a_fixed_seed_can_be_entered(self):
        window = self.window
        self.open_settings(lambda d: d.developer.setChecked(True))
        arm_dialog(lambda d: (d.hotseat.setChecked(True), d.seed.setValue(7)))
        press(window.menu.buttons["new"])
        spin()
        self.assertEqual(window.controller.engine.state.seed, 7)
        self.assertEqual((window.controller.state, window.windowTitle()), (S.HANDOFF, "PokéNexus"))   # 交接时标题是空的
        events.key(window.overlay.button, Qt.Key_Space)
        spin()
        self.assertEqual(window.controller.state, S.ACTING)
        self.assertIn("seed 7", window.windowTitle())                 # 开发模式下标题里写明 seed

    def test_developer_controls_stay_hidden_by_default(self):
        dialog = NewGameDialog(Settings(), self.window)
        dialog.show()
        spin()
        self.assertEqual((dialog.seed.isHidden(), dialog.scenario.isHidden(), dialog.scenario_label.isHidden()),
                         (True, True, True))
        dialog.show_developer(True)
        spin()
        self.assertEqual((dialog.seed.isHidden(), dialog.scenario.isHidden(), dialog.scenario_label.isHidden()),
                         (False, False, False))
        dialog.close()



class TestWatchingAndScenarios(WindowCase):
    def test_the_audience_sits_in_one_seats_place_and_sees_only_what_that_side_sees(self):
        window = self.window
        window.start(dict(HOTSEAT, ai_players=[0, 1], audience=1))
        spin()
        controller = window.controller
        self.assertEqual((controller.state, controller.humans(), controller.audience), (S.AI_TURN, [], 1))
        checked, deadline = 0, time.time() + SLOW
        while controller.engine.state.round < 2 and time.time() < deadline:
            spin(0.02)
            if controller.state == S.AI_TURN and window.current_screen() is window.battle:
                view = controller.view()                                   # 观众看到的：红方自己的投影
                self.assertEqual(int(view["meta"]["viewer"]), 1)
                self.assertEqual([b.text() for b in window.battle.hand.buttons()],
                                 ["%s\n%d AP" % (c["name"], c["ap"]) for c in view["you"]["hand"]])
                self.assertFalse(window.battle.interactive or window.overlay.isVisible())
                self.assertTrue(all(not button.isEnabled() for button, _owner in window.battle.action_bar.buttons()))
                checked += 1
        self.assertGreater(controller.engine.state.round, 1)              # AI 自己走到了第 2 轮
        self.assertGreater(checked, 0)

    def test_a_scenario_starts_where_the_ai_has_played_both_sides_up_to_a_round(self):
        self.window.close()
        window = self.window = make_window(self.folder.name, developer_menu=True)
        arm_dialog(lambda d: (d.versus.setChecked(True), d.ai_side.setCurrentIndex(0), d.scenario.setCurrentIndex(2)))
        press(window.menu.buttons["new"])                                  # "从第 6 轮开始"
        spin()
        controller = window.controller
        self.assertGreaterEqual(controller.engine.state.round, 6)
        self.assertEqual((controller.humans(), sorted(controller.agents)), ([0], [1]))
        self.assertIn(controller.state, (S.ACTING, S.AI_TURN))
        self.assertIs(window.current_screen(), window.battle)
        self.play_until(lambda c: c.state == S.FINISHED)                   # 接着下，能下完
        self.assertGreaterEqual(controller.engine.state.result.finished_round, 6)


def _within(widget, kind) -> bool:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, kind):
            return True
        parent = parent.parentWidget()
    return False


CLICKABLE = (QPushButton, QCheckBox, QComboBox, QRadioButton, QListWidget, QTableWidget, QSpinBox, QLineEdit, BoardView)


def managed(layout) -> List[QWidget]:
    """一个布局摆出来的控件：直接放的，和经它的子布局放的。"""
    out = []  # type: List[QWidget]
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if item.widget() is not None:
            out.append(item.widget())
        elif item.layout() is not None:
            out.extend(managed(item.layout()))
    return out


def named(widget) -> str:
    return widget.objectName() or type(widget).__name__


def overlapped(root) -> List[str]:
    """同一个布局摆出来的两个控件叠在一起：布局过时了（还按控件旧的尺寸在排）或者被压扁了。
    刻意叠在上面的东西（确认气泡、交接遮罩）不在布局里，不在这里管。"""
    problems = []
    for container in [root] + root.findChildren(QWidget):
        layout = container.layout()
        if layout is None or not container.isVisible():
            continue
        widgets = [widget for widget in managed(layout) if widget.isVisible()]
        for first, second in combinations(widgets, 2):
            if first.geometry().intersects(second.geometry()):
                problems.append("%s 里 %s 与 %s 重叠" % (named(container), named(first), named(second)))
    return problems


def truncated(root) -> List[str]:
    """表格里放不下、会被截掉的文字（表头与单元格各自的字体、各自两侧的留白）。"""
    problems = []
    for table in root.findChildren(QTableWidget):
        if not table.isVisible():
            continue
        metrics, header = table.fontMetrics(), table.horizontalHeader().fontMetrics()
        for column in range(table.columnCount()):
            width = table.columnWidth(column)
            title = table.horizontalHeaderItem(column)
            if title is not None and header.horizontalAdvance(title.text()) + 9 > width:
                problems.append("%s 表头「%s」放不下" % (named(table), title.text()))
            for row in range(table.rowCount()):
                cell = table.item(row, column)
                if cell is not None and cell.text() and metrics.horizontalAdvance(cell.text()) + 7 > width:
                    problems.append("%s 第 %d 行「%s」放不下" % (named(table), row, cell.text()))
    return problems


def squeezed(root) -> List[str]:
    """``root``（一屏或一个对话框）里被挤坏的控件：按钮、复选框、下拉框矮得放不下一行字；棋盘小于它的最小尺寸；
    不在滚动区里的可操作控件被完全遮住，或者伸出了 ``root`` 的边界；同一个布局摆出来的控件互相重叠；表格里的字放不下。
    滚动区里滚出去的内容不算。"""
    problems = overlapped(root) + truncated(root)
    line = APP.fontMetrics().height()
    for widget in [root] + root.findChildren(QWidget):
        if not widget.isVisible():
            continue
        name = widget.objectName() or type(widget).__name__
        if isinstance(widget, (QPushButton, QCheckBox, QComboBox, QRadioButton)) and widget.height() < line:
            problems.append("%s 只有 %d px 高（一行字 %d px）" % (name, widget.height(), line))
        if isinstance(widget, BoardView) and min(widget.width(), widget.height()) < 324:
            problems.append("棋盘只有 %d×%d" % (widget.width(), widget.height()))
        if isinstance(widget, CLICKABLE) and not _within(widget, QScrollArea) and not _within(widget, QComboBox):
            corner = widget.mapTo(root, QPoint(widget.width() - 1, widget.height() - 1))
            if widget.visibleRegion().isEmpty():
                problems.append("%s 被完全遮住" % name)
            elif not root.rect().contains(corner):
                problems.append("%s 伸出了边界（右下角在 %s，边界 %d×%d）" % (name, (corner.x(), corner.y()),
                                                                root.width(), root.height()))
    return problems


class TestLayoutAtEveryTargetSize(WindowCase):
    """窗口能缩到的最小尺寸（1180×700）与规格书点名的两个分辨率（1280×720、1920×1080）：
    每一屏、每个对话框上的控件都还点得到、看得全。"""
    SIZES = ((1180, 700), (1280, 720), (1920, 1080))

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        done = play(5)
        cls.spec = done.spectator_view()
        exported = replay_service.export(registry(), done.engine, Path(cls.folder.name) / "r.json")
        cls.player = replay_service.ReplayPlayer.load(registry(), exported)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        super().setUp()
        self.window.battle.choose = lambda *args: None      # 强化三选一：不弹真的选择框（它会模态地等人来答）

    def screens(self):
        """(说明, 把窗口摆成这个样子的函数)。"""
        window = self.window
        draft, deploy = draft_states()[0], deploy_state()
        action, augment = snapshots()["action"], snapshots()["augment"]

        def show(screen, *then):
            window.stack.setCurrentWidget(screen)
            for step in then:
                step()

        def with_handbook():                      # 排在最后：它打开的情报手册会一直开着
            window.battle.hud.handbook.setChecked(True)
            show(window.battle, lambda: window.battle.set_view(action[1], action[2], True), self.select_first_unit)

        return [
            ("主菜单", lambda: None),
            ("选秀屏", lambda: show(window.draft, lambda: window.draft.set_view(draft[0], draft[1], True))),
            ("部署屏", lambda: show(window.deploy, lambda: window.deploy.set_view(deploy[0], deploy[1], True))),
            ("对局屏", lambda: show(window.battle, lambda: window.battle.set_view(action[1], action[2], True),
                                   self.select_first_unit)),
            ("强化三选一时的对局屏", lambda: window.battle.set_view(augment[1], augment[2], True)),
            ("结算屏", lambda: show(window.result, lambda: window.result.set_view(self.spec))),
            ("回放屏", lambda: show(window.replay, lambda: window.replay.load(self.player, omniscient=True))),
            ("开着情报手册的对局屏", with_handbook),
        ]

    def select_first_unit(self):
        battle = self.window.battle
        unit = next(u for u in battle.board.model.units if u.owner == battle.viewer and not u.dormant)
        events.click(battle.board, events.center(battle.board.tile_rect(unit.position)))

    def test_every_screen_stays_usable(self):
        for label, prepare in self.screens():
            prepare()
            for width, height in self.SIZES:
                self.window.resize(width, height)
                spin(0.1)                                   # 滚动区延迟到下一轮事件循环才量得准
                self.assertEqual(squeezed(self.window.current_screen()), [], "%s @ %d×%d" % (label, width, height))

    def test_opening_the_handbook_does_not_shrink_the_board_at_the_default_size(self):
        """情报手册是加在右侧的一栏：默认窗口大小下棋盘本来就受高度限制，展开手册后格子一格都不变小；
        缩到最小窗口时棋盘才让出宽度（上面的布局测试管它没被挤坏）。"""
        battle = self.window.battle
        self.window.stack.setCurrentWidget(battle)
        battle.set_view(snapshots()["action"][1], snapshots()["action"][2], True)
        for width, height in ((1600, 900), (1920, 1080)):
            self.window.resize(width, height)
            spin(0.15)
            before = battle.board.cell_size()
            self.assertGreaterEqual(before, 60, "%d×%d" % (width, height))
            battle.hud.handbook.setChecked(True)
            spin(0.15)
            self.assertEqual(battle.board.cell_size(), before, "%d×%d" % (width, height))
            self.assertTrue(battle.handbook.isVisible())
            battle.hud.handbook.setChecked(False)
            spin(0.15)
        self.window.resize(1180, 700)
        spin(0.15)
        full = battle.board.cell_size()
        battle.hud.handbook.setChecked(True)
        spin(0.15)
        self.assertLess(battle.board.cell_size(), full)                    # 最小窗口下：手册要占一栏，棋盘让出宽度
        self.assertGreaterEqual(battle.board.cell_size() * 9, 324)

    def test_every_dialog_fits_and_stays_usable(self):
        (self.path("saves")).mkdir()
        save_service.save(registry(), play(1, stop=lambda c: len(c.records) >= 14).engine, self.path("saves") / "s.json")
        candidates = snapshots()["augment"][1]["augment"]["candidates"]
        dialogs = [NewGameDialog(Settings({"developer_menu": True}), self.window), SettingsDialog(Settings(), self.window),
                   LoadSaveDialog(self.path("saves"), self.window), LoadSaveDialog(self.path("saves"), self.window, kind="replay"),
                   AugmentDialog("第 5 轮强化：三选一", candidates, snapshots()["augment"][2], {})]
        for dialog in dialogs:
            dialog.show()
            spin(0.1)
            self.assertEqual(squeezed(dialog), [], dialog.objectName())
            self.assertLessEqual((dialog.width(), dialog.height()), self.SIZES[0], dialog.objectName())
            dialog.hide()
            dialog.setParent(None)
            dialog.deleteLater()
            spin()


class TestWithLargerFonts(unittest.TestCase):
    def test_the_layout_checks_also_hold_with_20_percent_larger_fonts(self):
        """这个测试环境是离屏平台、100 DPI；本机的屏幕是 125% 缩放，字大五分之一。结算屏的四张表就是在那里
        叠到过一起的，而这里的同一套检查是绿的。所以把字体 DPI 调到 120，另起一个进程把布局检查原样再跑一遍。"""
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_FONT_DPI="120")
        done = subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest",
                               "tests.acceptance.test_ui_window.TestLayoutAtEveryTargetSize"],
                              env=env, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = done.stdout.decode("utf-8", "replace")
        self.assertRegex(output, r"Ran \d+ tests? in")
        self.assertEqual(done.returncode, 0, output)


if __name__ == "__main__":
    unittest.main()
