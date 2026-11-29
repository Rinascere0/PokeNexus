"""M4 结算屏、回放屏、动画：对局结束之后的东西。

- 结算屏只在对局结束后进入，数据是全知视图；回放屏在一份校验过的回放上前进 / 后退、按视角显示
- 动画只是把已经发生的结果演一遍：开或关、看完或跳过，板面都还是规则算出来的那一个
"""

import tempfile
import unittest
from pathlib import Path
from typing import List

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QPushButton, QVBoxLayout, QWidget

from nexus.ai.rule_agent import RuleAgent
from nexus.app import replay_service
from nexus.app.match_controller import ControllerState as S, MatchController
from nexus.core.events import ViewerEvent
from nexus.presentation import events, view_model as vm
from nexus.presentation.animator import BANNER_MS, MAX_TOTAL_MS, Animator
from nexus.presentation.assets import AssetStore
from nexus.presentation.board.board_view import BoardView
from nexus.presentation.result_text import ap_text, detail_lines, headline, roster_rows, vp_table
from nexus.presentation.screens.replay_screen import OMNISCIENT, SIDES, ReplayScreen, action_text
from nexus.presentation.screens.result_screen import ResultScreen
from tests.acceptance.test_m4_app import SCRIPT, play, turn
from tests.acceptance.test_ui_window import truncated
from tests.helpers import registry
from tests.ui_helpers import press, spin, wait_until, widget_texts


def move_presentation():
    """AI 对 AI（观众坐在蓝方位置）里第一次移动：之前的板面、这位观众看到的事件、之后的投影。"""
    controller = MatchController(registry(), RuleAgent)
    controller.new_game(5, ai_players=(0, 1), audience=0)
    for _step in range(3000):
        if controller.state == S.AI_TURN:
            before = controller.view()
            result = controller.ai_step()
            if result.accepted and any(event.kind == "moved" for event in result.events):
                assert controller.state == S.PRESENTING
                return before, list(controller.events), controller.view()
        else:
            turn(controller, SCRIPT)
    raise AssertionError("这一局里没有移动")


class EndCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.controller = play(5)
        cls.spec = cls.controller.spectator_view()
        unfinished = play(7, ai_players=(0, 1), stop=lambda c: len(c.records) >= 30)
        cls.done_path = replay_service.export(registry(), cls.controller.engine, Path(cls.folder.name) / "done.json")
        cls.open_path = replay_service.export(registry(), unfinished.engine, Path(cls.folder.name) / "open.json")

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()


class ScreenCase(EndCase):
    def setUp(self):
        self.hosts = []

    def tearDown(self):
        for host in self.hosts:
            host.close()
        spin()

    def show(self, screen):
        """把一个屏单独放进一个顶层窗口显示出来（不接主窗口：屏上的按钮只连着我们自己的记录器）。"""
        host = QWidget()
        box = QVBoxLayout(host)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(screen)
        host.resize(1600, 900)
        pristine = widget_texts(screen)
        host.show()
        self.hosts.append(host)
        spin()
        return pristine


class TestResultScreen(ScreenCase):
    def test_it_shows_how_the_game_was_decided_with_the_full_truth_underneath(self):
        result = ResultScreen(AssetStore())
        pristine = self.show(result)
        result.set_view(self.spec)
        spin()
        game = self.spec["result"]
        self.assertIn(headline(game), result.head.text())
        self.assertIn("终局分：蓝方 %d · 红方 %d" % (int(game["vp"][0]["total"]), int(game["vp"][1]["total"])),
                      result.sub.text())
        self.assertEqual([table.rowCount() for table in result.tables], [7, 11, 6, 6])
        self.assertEqual([[result.vp.item(row, column).text() for column in range(3)] for row in range(7)], vp_table(game))
        for owner in (0, 1):
            shown = [result.rosters[owner].item(row, 0).text() for row in range(6)]
            self.assertEqual(shown, [row[0] for row in roster_rows(self.spec, owner)])
            self.assertEqual(result.details[owner].text(), "\n".join(detail_lines(self.spec, owner)))   # 强化与 AP 消耗的明细
            # 悬停附注挂在这一方自己的格上：蓝方第 4 列、红方第 5 列（以前红方的强化挂在蓝方的格上，蓝方的挂在"进化"那一行）
            self.assertEqual(result.stats.item(7, 4 + owner).toolTip(), "、".join(
                a["name"] for a in self.spec["players"][owner]["augment_details"]))
            self.assertEqual(result.stats.item(8, 4 + owner).toolTip(), ap_text(self.spec["players"][owner]))
            self.assertEqual(result.stats.item(8, 1 + owner).toolTip(), "")                # 左边那块同一行的格上没有附注
        alive = sorted(int(u["id"]) for u in self.spec["units"] if u["position"] is not None)
        self.assertEqual(sorted(u.unit_id for u in result.board.model.units), alive)      # 最终局面：所有单位都在
        unit = next(u for u in self.spec["units"] if u["position"] is not None)
        events.hover(result.board, events.center(result.board.tile_rect(int(unit["position"]))))
        lines = vm.spectator_tile_lines(self.spec, int(unit["position"]))
        self.assertEqual((result.unit_panel.title.text(), result.unit_panel.body.text()), (lines[0], "\n".join(lines[1:])))
        result.clear()
        self.assertEqual(([table.rowCount() for table in result.tables], result.head.text(), result.board.model.units),
                         ([0, 0, 0, 0], "", []))
        self.assertEqual(widget_texts(result), pristine)
        # 四张表里的字都放得下（列宽按当前字体的文字宽度算，屏幕缩放大了也不截字）；右栏正好装得下它们并排
        result.set_view(self.spec)
        spin()
        self.assertEqual(truncated(result), [])
        self.assertEqual(result.roster_titles[0].toolTip(), "「A ← B」表示 A 是选秀时的 B 进化而来的")
        content = result.scroller.widget().layout().minimumSize().width()
        self.assertLessEqual(content, result.scroller.viewport().width())
        self.assertEqual(result.scroller.horizontalScrollBar().maximum(), 0)
        self.assertTrue(all(result.details[owner].y() >= result.rosters[owner].geometry().bottom() for owner in (0, 1)))

    def test_buttons(self):
        result = ResultScreen(AssetStore())
        self.show(result)
        pressed = []  # type: List[str]
        result.againRequested.connect(lambda: pressed.append("again"))
        result.saveReplayRequested.connect(lambda: pressed.append("save"))
        result.spectateRequested.connect(lambda: pressed.append("spectate"))
        result.menuRequested.connect(lambda: pressed.append("menu"))
        for name in ("result_again", "result_save_replay", "result_spectate", "result_menu"):
            press(result.buttons[name])
        self.assertEqual(pressed, ["again", "save", "spectate", "menu"])


class TestReplayScreen(ScreenCase):
    def test_an_unfinished_replay_is_seen_through_the_eyes_of_one_side_only(self):
        replay = ReplayScreen(AssetStore())
        pristine = self.show(replay)
        player = replay_service.ReplayPlayer.load(registry(), self.open_path)
        replay.load(player, omniscient=True)                      # 对局没结束：想要全知视角也不给
        self.assertFalse(replay.omniscient)
        self.assertEqual([replay.perspective.itemText(i) for i in range(replay.perspective.count())], list(SIDES))
        self.assertEqual((replay.index, replay.last), (player.length - 1, player.length - 1))
        for side in (0, 1):
            replay.perspective.setCurrentIndex(side)
            view = player.view_for(side, replay.index)
            self.assertEqual([b.text() for b in replay.hand.buttons()],
                             ["%s\n%d AP" % (c["name"], c["ap"]) for c in view["you"]["hand"]])    # 他的手牌
            self.assertEqual(sorted((u.key, u.position) for u in replay.board.model.units),
                             sorted((u.key, u.position) for u in vm.build_board(view).units))      # 他看得见的单位
        names = [button.objectName() for button in replay.findChildren(QPushButton)]
        self.assertFalse([n for n in names if n.startswith("action_") or n == "end_turn"])         # 回放里没有提交入口
        press(replay.buttons["replay_first"])
        self.assertEqual(replay.index, 0)
        starting = player.view_for(1, 0)["you"]["hand"]
        self.assertEqual([b.text() for b in replay.hand.buttons()],
                         ["%s\n%d AP" % (c["name"], c["ap"]) for c in starting])          # 开局时的起手牌
        self.assertIn("开局（还没有任何命令）", replay.info.text())
        replay.show_step(1)
        step = player.steps[1]
        self.assertEqual(replay.info.text(), "第 %d 轮 · %s 行动" % (int(step.state.round), vm.side_name(step.action.actor_player)))
        press(replay.buttons["replay_prev"])
        self.assertEqual(replay.index, 0)
        events.key(replay, Qt.Key_End)
        self.assertEqual(replay.index, replay.last)
        replay.clear()
        self.assertEqual((replay.player, replay.hand.buttons(), replay.log.toPlainText()), (None, [], ""))
        self.assertEqual(widget_texts(replay), pristine)

    def test_autoplay_runs_until_it_is_paused_or_reaches_the_end(self):
        replay = ReplayScreen(AssetStore())
        self.show(replay)
        replay.load(replay_service.ReplayPlayer.load(registry(), self.open_path))
        press(replay.buttons["replay_first"])
        press(replay.buttons["replay_play"])
        self.assertTrue(replay.timer.isActive())
        self.assertTrue(wait_until(lambda: replay.index >= 2))                            # 一步约 0.7 秒
        press(replay.buttons["replay_play"])
        self.assertFalse(replay.timer.isActive())
        stopped = replay.index
        spin(0.05)
        self.assertEqual(replay.index, stopped)
        press(replay.buttons["replay_last"])
        press(replay.buttons["replay_play"])                                              # 已经是最后一步：播不动
        self.assertEqual((replay.timer.isActive(), replay.index), (False, replay.last))

    def test_a_finished_replay_can_be_seen_omniscient(self):
        replay = ReplayScreen(AssetStore())
        self.show(replay)
        player = replay_service.ReplayPlayer.load(registry(), self.done_path)
        replay.load(player, omniscient=True)
        self.assertTrue(replay.omniscient)
        self.assertEqual([replay.perspective.itemText(i) for i in range(replay.perspective.count())],
                         list(SIDES) + [OMNISCIENT])
        spec = player.spectator_view()
        self.assertEqual([b.text() for b in replay.hand.buttons()], [
            "%s · %s\n%d AP" % (vm.side_name(p["id"]), c["name"], c["ap"]) for p in spec["players"] for c in p["hand"]])
        self.assertTrue(all(not b.isEnabled() for b in replay.hand.buttons()))            # 双方的手牌都列出来，只看不点
        self.assertEqual(sorted(u.unit_id for u in replay.board.model.units),
                         sorted(int(u["id"]) for u in spec["units"] if u["position"] is not None))
        replay.show_step(4)
        step = player.steps[4]
        self.assertEqual(replay.info.text(), "第 %d 轮 · %s：%s" % (
            int(step.state.round), vm.side_name(step.action.actor_player), action_text(step.action, spec)))
        replay.slider.setValue(2)
        self.assertEqual(replay.index, 2)


class TestAnimator(unittest.TestCase):
    def setUp(self):
        self.board = BoardView(AssetStore())
        self.board.resize(640, 640)
        self.board.show()
        self.animator = Animator(self.board)
        self.finished = []  # type: List[int]
        self.animator.finished.connect(lambda: self.finished.append(1))
        spin()

    def tearDown(self):
        self.animator.abort()
        self.board.close()
        spin()

    def move(self, enabled=True):
        """把真实对局里的一次移动交给动画：棋盘先画上规则算出来的结果，再让它演"走了哪几格"。返回这份板面。"""
        before, shown, after = move_presentation()
        self.board.set_model(vm.build_board(after), 0)
        self.animator.enabled = enabled
        self.animator.play(shown, vm.build_board(before))
        return self.board.model

    def test_with_animations_off_it_finishes_at_once(self):
        model = self.move(enabled=False)
        self.assertEqual((self.finished, self.animator.busy, self.board.banner, self.board.sliding),
                         ([1], False, None, None))
        self.assertIs(self.board.model, model)

    def test_with_animations_on_it_finishes_by_itself_and_the_board_is_unchanged(self):
        self.animator.speed = 3.0
        model = self.move()
        self.assertEqual((self.finished, self.animator.busy), ([], True))       # 移动要演一会儿
        self.assertTrue(wait_until(lambda: self.finished == [1]))
        self.assertEqual((self.animator.busy, self.board.banner, self.board.sliding), (False, None, None))
        self.assertIs(self.board.model, model)                                   # 动画不改板面：它就是规则算出来的那一份

    def test_skipping_ends_it_and_aborting_ends_it_silently(self):
        self.move()
        self.animator.skip()                                                     # "跳过动画"：立刻结束，照常发 finished
        self.assertEqual((self.finished, self.animator.busy), ([1], False))
        self.move()
        self.animator.abort()                                                    # 清屏、换观看者：不声不响地丢下
        self.assertEqual((self.finished, self.animator.busy), ([1], False))
        self.move()
        self.assertTrue(wait_until(lambda: self.finished == [1, 1]))

    def test_nothing_to_show_and_a_very_long_batch(self):
        self.board.set_model(vm.BoardModel(), None)
        self.animator.play([], vm.BoardModel())
        self.assertEqual(self.finished, [1])
        banners = [ViewerEvent("round_started", "第 %d 轮开始" % n, {"round": n}) for n in range(30)]
        self.assertEqual([step[0] for step in self.animator.plan(banners, vm.BoardModel())], ["banner"] * 30)
        self.animator.play(banners, vm.BoardModel())
        self.assertEqual(self.board.banner, "第 0 轮开始")
        self.assertLessEqual(30 * BANNER_MS * self.animator._scale, MAX_TOTAL_MS)   # 再长的一批也压在时限以内


if __name__ == "__main__":
    unittest.main()
