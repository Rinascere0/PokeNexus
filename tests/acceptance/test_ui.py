"""M4：界面上的热座交接保密（T35）与主流程（T40）。全部在真实的 ``MainWindow`` 上、离屏跑。

- 三整局只靠界面走完（``tests/ui_pathbot.py``：规则 AI 出主意、界面来执行），每一局都从主菜单的
  "新对局"开始，经过选秀、部署、战斗，到结算屏：
  热座（快速交接）、热座（每次换人都交接、各自看播报）、人机
- 每走一步，``tests/ui_secrecy.py`` 核对一遍屏上只有当前这位玩家自己该看到的东西（T35）
- 主菜单 → 观战（AI 对 AI）→ 结算 → 保存回放 → 全知回放 → 主菜单，全程不用开发者菜单（T40）
"""

import tempfile
import time
import unittest
from pathlib import Path
from typing import Dict, Set
from unittest import mock

from PyQt5.QtCore import Qt

from nexus.ai.rule_agent import RuleAgent
from nexus.app import replay_service
from nexus.app.match_controller import ControllerState as S, MatchController
from nexus.core.enums import ActionKind
from nexus.presentation import events
from nexus.presentation.result_text import headline
from tests import ui_pathbot, ui_secrecy
from tests.helpers import RARE_ACTIONS, registry
from tests.ui_helpers import MainWindow, arm_dialog, make_window, press, spin, wait_until, widget_texts

#: 对局键 → (AI 执哪几方, 对局的 seed, 窗口设置, 是否让少见行动优先)
GAMES = {
    "hotseat": ([], 5, {"fast_handoff": True}, False),
    "reveal": ([], 24, {"fast_handoff": False}, True),
    "versus": ([1], 15, {}, True),
}
INTERCEPT = [True, True]
PLAYED = {}  # type: Dict[str, "Played"]


class Played(object):
    def __init__(self, window: MainWindow, bot: ui_pathbot.PathBot, stats: Dict[str, int], seconds: float) -> None:
        controller, state = window.controller, window.controller.engine.state
        self.seed = int(state.seed)
        self.steps, self.seconds = 0, seconds
        self.records = [(r.round, r.actor, r.kind, r.ai) for r in controller.records]
        #: 相邻两条命令换了行动者的次数——每一次都必须先经过交接
        self.actor_changes = sum(1 for before, after in zip(self.records, self.records[1:]) if before[1] != after[1])
        self.human_commands = sum(1 for record in self.records if not record[3])   # 人机对局里 AI 的命令不走界面
        self.result = state.result
        self.state_hash = controller.engine.state_hash()
        self.on_result_screen = window.current_screen() is window.result
        self.headline = headline(controller.spectator_view()["result"])
        self.title = window.windowTitle()
        self.screen_texts = "\n".join(widget_texts(window.result))
        self.raw_keys = ui_secrecy.raw_keys(self.screen_texts)          # 结算屏上不该有内部名字（英文键）
        self.planned, self.submitted = bot.planned, bot.submitted
        self.handbook_open = not window.battle.handbook.isHidden()
        self.unreachable = bot.unreachable
        self.kinds, self.entries, self.dialogs = bot.kinds, bot.entries, bot.dialogs
        self.stats = stats


def play(key: str) -> Played:
    """从主菜单点"新对局"开一局，用 PathBot 把它只靠界面走到结算，边走边核对保密。
    同一局在一个进程里只走一次（三局合计约一分钟）。"""
    if key in PLAYED:
        return PLAYED[key]
    agents, seed, settings, curious = GAMES[key]
    brain = ui_pathbot.CuriousAgent(RARE_ACTIONS) if curious else None
    with tempfile.TemporaryDirectory() as folder:
        window = make_window(folder, agent_factory=(lambda: ui_pathbot.CuriousAgent(RARE_ACTIONS)) if curious else RuleAgent,
                             **settings)
        try:
            with mock.patch("random.randint", return_value=seed):   # 开发者菜单关着时 seed 由程序随机：替它抽一个固定的
                arm_dialog(lambda dialog: _choose_mode(dialog, agents))
                press(window.menu.buttons["new"])
            spin()
            assert controller_started(window), "新对局对话框没有开成对局"
            bot = ui_pathbot.PathBot(window, brain=brain)
            bot.pace = 0.012
            if key == "reveal":
                window.battle.hud.handbook.setChecked(True)   # 这一局开着情报手册下：它也每一步都过保密核对
            watch = ui_secrecy.SecrecyWatch(window)
            bot.watch = watch
            started = time.time()
            steps = bot.play()
            game = Played(window, bot, dict(watch.stats), time.time() - started)
            game.steps = steps
        finally:
            window.close()
            spin()
    PLAYED[key] = game
    return game


def controller_started(window: MainWindow) -> bool:
    """对局开起来了：热座先停在交接遮罩（下面还是主菜单），人机直接轮到人。"""
    controller = window.controller
    if controller.engine is None or controller.state == S.IDLE:
        return False
    return window.overlay.isVisible() or window.current_screen() in window.game_screens


def _choose_mode(dialog, ai_players) -> None:
    if not ai_players:
        dialog.hotseat.setChecked(True)
    else:
        dialog.versus.setChecked(True)
        dialog.ai_side.setCurrentIndex(0)              # AI 执红方


def headless(game: Played, curious: bool) -> str:
    """不开界面，把同一局（同一批决策者）直接交给控制器走完，返回终局的状态哈希。"""
    factory = (lambda: ui_pathbot.CuriousAgent(RARE_ACTIONS)) if curious else RuleAgent
    controller = MatchController(registry(), factory)
    controller.new_game(game.seed, ai_players=(0, 1), intercept_enabled=INTERCEPT)
    for _step in range(20000):
        if controller.state == S.FINISHED:
            return controller.engine.state_hash()
        if controller.state == S.AI_TURN:
            controller.ai_step()
        else:
            controller.presentation_done()
    raise AssertionError("不开界面的这一局没有停下来")


class TestHotseatHandoffOnScreen(unittest.TestCase):
    """T35 热座交接：前一方手牌 / 情报 / 隐藏格不可见。核对本身在 ``SecrecyWatch`` 里，每走一步做一遍。"""

    def test_at_every_handoff_the_screen_holds_nothing_of_either_player(self):
        for key in ("hotseat", "reveal"):
            with self.subTest(game=key):
                game = play(key)
                self.assertEqual(game.unreachable, [])
                self.assertGreaterEqual(game.stats["handoffs"], game.actor_changes)   # 每次换人都经过交接
        self.assertGreater(play("reveal").stats["handoffs"], len(play("reveal").records))   # 不开快速交接：另一方也要看播报

    def test_the_checks_really_had_something_to_catch(self):
        """上面那几条"屏上没有了"要有意义，得先确认平时这些东西确实在屏上。"""
        for key in GAMES:
            with self.subTest(game=key):
                stats = play(key).stats
                self.assertGreater(stats["steps"], stats["handoffs"])
                self.assertGreater(stats["hand_on_screen"], 20)                   # 玩家自己的手牌名确实显示出来过
                self.assertGreater(stats["private_strings"], 100)                 # 另一位玩家手里确实有私有信息要保护
                self.assertEqual(stats["others_private_checked"], stats["steps"] - stats["handoffs"])

    def test_a_hidden_pick_is_revealed_to_its_owner_only(self):
        for key in ("hotseat", "reveal"):
            with self.subTest(game=key):
                self.assertGreater(play(key).stats["reveals"], 0)

    def test_with_the_handbook_open_its_private_line_is_gone_at_every_handoff(self):
        """开着情报手册下一整局热座：手册里"你的情报"一行跟着当前这位玩家的投影变；每次交接之后，
        屏上的文字（包括手册）与从没下过棋的窗口一字不差——核对在 ``SecrecyWatch`` 里，每走一步做一遍。"""
        game = play("reveal")
        self.assertTrue(game.handbook_open)
        self.assertGreater(game.stats["handoffs"], len(game.records))

    def test_the_fixed_words_of_the_interface_are_collected_whatever_the_python(self):
        """``static_vocabulary`` 从语法树里取界面源码写死的文字（私有名字同时也是这些词的，不算泄露）：3.7 把
        字符串解析成 ``ast.Str``，3.8 起是 ``ast.Constant``，两边都要取到；取不到的话固定用词会被当成内部名字。"""
        words = ui_secrecy.static_vocabulary()
        self.assertIn("结束轮次", words)
        self.assertGreater(len(words), 10000)

    def test_nothing_on_screen_is_an_internal_name(self):
        """屏上写给人看的名字都该是中文。对局途中每一步都核对（``SecrecyWatch``：屏上所有文字里不许出现
        三个字母以上的英文词，面板缩写与按键名除外）；这里再核对结算屏，并确认这个检查抓得到东西。"""
        self.assertEqual(ui_secrecy.raw_keys("进化为 路卡利欧（新技能 close_combat；支付 进化石）"), ["close_combat"])
        self.assertEqual(ui_secrecy.raw_keys("对 敌方T1（FIGHTING·攻击） 造成 3 点伤害"), ["FIGHTING"])
        self.assertEqual(ui_secrecy.raw_keys("蓝方：guard\n种类：consumable"), ["consumable", "guard"])
        self.assertEqual(ui_secrecy.raw_keys(
            "<b style='color:#4da3ff'>皮卡丘</b> HP 6 · ATK 2 · ARM 0 · MOV 3　Esc / 右键取消　Enter 确认"), [])
        for key in GAMES:
            with self.subTest(game=key):
                game = play(key)
                self.assertEqual(game.raw_keys, [], "结算屏上出现了内部名字")
                self.assertGreater(game.stats["others_private_checked"], 100)      # 途中每一步都核对过

    def test_playing_against_the_ai_never_hands_the_device_over(self):
        game = play("versus")
        self.assertEqual((game.stats["handoffs"], game.stats["reveals"]), (0, 1))   # 暗牌照样只向本人揭示，但不用交接
        self.assertGreater(game.stats["steps"], 100)
        self.assertEqual(sorted(set(actor for _round, actor, _kind, ai in game.records if not ai)), [0])


class TestPlayedThroughTheInterface(unittest.TestCase):
    """T40 UI 主流程：主菜单 → 选秀 → 部署 → 战斗 → 结算，不需要开发者操作。"""

    def test_three_whole_games_reach_the_result_screen(self):
        for key in GAMES:
            with self.subTest(game=key):
                game = play(key)
                self.assertTrue(game.on_result_screen, "对局结束后没有切到结算屏")
                self.assertIn(game.headline, game.screen_texts)                 # 结算屏上写着一句话结论
                self.assertIn("终局分：蓝方", game.screen_texts)
                self.assertEqual(len(game.submitted), game.human_commands)       # 人的每一条命令都是从界面上提交的
                self.assertNotIn("seed", (game.title + game.screen_texts).lower())   # seed 对玩家隐藏到结局
        print("\nT40 界面走子：", "; ".join("%s %d 条命令 / %d 步 / %.1f 秒" % (
            key, len(play(key).records), play(key).steps, play(key).seconds) for key in GAMES))

    def test_every_command_was_submitted_through_the_interface_exactly_as_chosen(self):
        for key in GAMES:
            with self.subTest(game=key):
                game = play(key)
                self.assertEqual(game.unreachable, [], "有的合法命令在界面上走不通")
                self.assertEqual(game.submitted, game.planned)
                self.assertGreater(len(game.submitted), 50)

    def test_the_game_played_on_the_interface_ends_exactly_like_one_played_without_it(self):
        for key in GAMES:
            with self.subTest(game=key):
                self.assertEqual(play(key).state_hash, headless(play(key), GAMES[key][3]))

    def test_every_kind_of_command_has_been_submitted_through_the_interface(self):
        kinds = set()  # type: Set[str]
        for key in GAMES:
            kinds |= play(key).kinds
        self.assertEqual(kinds, set(kind.name for kind in ActionKind))

    def test_every_way_in_and_every_dialog_was_exercised(self):
        entries, dialogs = set(), set()  # type: Set[str], Set[str]
        for key in GAMES:
            entries |= set(name.split(":")[0] for name in play(key).entries)
            dialogs |= play(key).dialogs
        self.assertTrue({"bar", "panel_skill", "hand_card"} <= entries, entries)
        self.assertEqual(dialogs, {"augment_dialog", "pick_dialog", "pick_card", "pick_target"})


class TestMainMenuFlow(unittest.TestCase):
    """T40：主菜单 → 观战（AI 对 AI）→ 结算 → 保存回放 → 全知回放 → 主菜单；再用主菜单打开回放、再开一局热座。
    全程是默认设置：开发者菜单关着。"""

    def test_watch_an_ai_game_then_replay_it_and_come_back(self):
        with tempfile.TemporaryDirectory() as folder:
            window = make_window(folder)
            try:
                self._flow(window, Path(folder))
            finally:
                window.close()
                spin()

    def _flow(self, window: MainWindow, folder: Path) -> None:
        controller = window.controller
        self.assertIs(window.current_screen(), window.menu)
        self.assertEqual(window.windowTitle(), "PokéNexus")
        self.assertFalse(window.settings.developer_menu)
        self.assertTrue(window.battle.export.isHidden() and window.battle.debug.isHidden())   # 导出回放、全图调试属于开发菜单
        self.assertFalse(window.menu.buttons["load"].isEnabled())                             # 还没有存档
        # 开发者菜单关着时 seed 是随机的：替它抽一个固定的，这一局可以复现
        with mock.patch("random.randint", return_value=39):
            arm_dialog(lambda dialog: dialog.watch.setChecked(True))
            press(window.menu.buttons["new"])
        spin()
        self.assertEqual((sorted(controller.humans()), controller.audience, controller.viewer), ([], 0, 0))
        self.assertIn(window.current_screen(), window.game_screens)
        phases, screens = self._run_to_the_end(window)
        self.assertTrue({"DRAFT", "DEPLOY", "ACTION"} <= phases, phases)
        self.assertTrue({window.draft, window.deploy, window.battle} <= screens, "选秀 → 部署 → 战斗没有都走到")
        self.assertIs(window.current_screen(), window.result)
        self.assertIn(headline(controller.spectator_view()["result"]), window.result.head.text())
        self.assertNotIn("seed", (window.windowTitle() + "\n".join(widget_texts(window))).lower())
        self.assertEqual(ui_secrecy.raw_keys("\n".join(widget_texts(window))), [])       # 结算屏：没有内部名字
        press(window.result.buttons["result_save_replay"])                # 保存回放
        spin()
        files = sorted((folder / "replays").glob("*.json"))
        self.assertEqual(len(files), 1)
        player = replay_service.ReplayPlayer.load(registry(), files[0])
        self.assertTrue(player.finished)
        self.assertEqual(player.length, len(controller.records) + 1)
        press(window.result.buttons["result_spectate"])                   # 全知回放
        spin()
        self._check_replay(window, omniscient=True)
        self.assertEqual(ui_secrecy.raw_keys("\n".join(widget_texts(window))), [])       # 全知回放：没有内部名字
        press(window.replay.menu)                                         # 回主菜单
        spin()
        self.assertIs(window.current_screen(), window.menu)
        self.assertEqual((controller.state, window.windowTitle()), (S.IDLE, "PokéNexus"))
        arm_dialog()
        press(window.menu.buttons["replay"])                              # 主菜单 → 回放：先从玩家视角看
        spin()
        self._check_replay(window, omniscient=False)
        self.assertEqual(ui_secrecy.raw_keys("\n".join(widget_texts(window))), [])       # 玩家视角回放：没有内部名字
        window.replay.perspective.setCurrentIndex(window.replay.perspective.count() - 1)
        spin()
        self.assertTrue(window.replay.omniscient)
        press(window.replay.menu)
        spin()
        arm_dialog(lambda dialog: dialog.hotseat.setChecked(True))        # 主菜单 → 新对局 → 热座
        press(window.menu.buttons["new"])
        spin()
        self.assertEqual((controller.state, controller.handoff_to, controller.view()), (S.HANDOFF, 0, None))
        self.assertTrue(window.overlay.isVisible())

    @staticmethod
    def _run_to_the_end(window: MainWindow, limit: float = 120.0):
        """让事件循环转下去，直到对局自己走完；返回 (经过的阶段, 显示过的屏)。"""
        controller = window.controller
        phases, screens, deadline = set(), set(), time.time() + limit
        while controller.state != S.FINISHED and time.time() < deadline:
            phases.add(str(controller.engine.state.phase.name))
            screens.add(window.current_screen())
            spin(0.02)
        assert controller.state == S.FINISHED, "AI 对 AI 的对局没有自己走完（状态 %s）" % controller.state
        return phases, screens

    @staticmethod
    def _check_replay(window: MainWindow, omniscient: bool) -> None:
        replay = window.replay
        assert window.current_screen() is replay
        assert (replay.omniscient, replay.perspective.count()) == (omniscient, 3), "视角列表或全知开关不对"
        assert ("（全知）" in window.windowTitle()) == omniscient
        assert replay.index == replay.last, "打开时应停在最后一步"
        events.key(replay, Qt.Key_Home)
        assert replay.index == 0
        events.key(replay, Qt.Key_Right)
        assert replay.index == 1
        press(replay.buttons["replay_prev"])
        assert replay.index == 0
        press(replay.buttons["replay_next"])
        assert replay.index == 1
        press(replay.buttons["replay_last"])
        assert replay.index == replay.last
        replay.slider.setValue(3)
        assert replay.index == 3
        press(replay.buttons["replay_first"])
        press(replay.buttons["replay_play"])                             # 自动播放
        assert wait_until(lambda: replay.index >= 2), "回放没有自动播放"
        press(replay.buttons["replay_play"])
        assert not replay.timer.isActive()


if __name__ == "__main__":
    unittest.main()
