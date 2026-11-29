"""M4 对局屏：在真实的投影与合法命令上，只靠鼠标和键盘操作对局屏（不经过主窗口的刷新）。

合法目标、费用、预览全部来自引擎给出的命令。这里核对的是：界面把它们如实列了出来，玩家的每一步操作
（选单位 → 按按钮 → 点格 / 选一项 → 确认）只会提交引擎给出的合法命令之一，取消与退出不提交任何东西。
"""

import tempfile
import unittest
from typing import Any, Dict, List, Tuple

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFontInfo
from PyQt5.QtWidgets import QLabel, QPushButton

from nexus.core.actions import ActionKind, CommandOption
from nexus.core.engine.spectator import build_spectator_view
from nexus.presentation import events, handbook_text, theme
from nexus.presentation import view_model as vm
from nexus.presentation import battle_text
from nexus.presentation.battle_text import describe
from nexus.presentation.settings import Settings
from tests.acceptance.test_ui_model import decisions, first_state
from tests.helpers import CuriousAgent, registry
from tests.ui_helpers import make_window, press, spin, widget_texts

SNAP = {}  # type: Dict[str, tuple]


def snapshots() -> Dict[str, tuple]:
    """从真实对局里取几个决策点，整个模块只取一次（每个都是 (控制器, 决策者的投影, 合法命令)……）：
    action     第 1 轮轮到蓝方行动
    augment    第 2 轮的强化三选一
    routes     同一个暗格可以从两个位置去探索；第四项是 [路径短的, 路径长的]
    momentum   击倒之后的战斗惯性免费移动"""
    if not SNAP:
        for controller, view, options in decisions(5):
            phase = str(view["meta"]["phase"])
            if "action" not in SNAP and phase == "ACTION":
                SNAP["action"] = (controller, view, options)
            if "augment" not in SNAP and phase == "AUGMENT_CHOICE":
                SNAP["augment"] = (controller, view, options)
            routes = {}  # type: Dict[Tuple[Any, Any], List[CommandOption]]
            for option in options:
                if option.action.kind == ActionKind.MOVE_EXPLORE:
                    routes.setdefault((option.action.unit_id, option.action.target_tile), []).append(option)
            pairs = [sorted(group, key=lambda o: len(o.action.path)) for group in routes.values()
                     if len(set(tuple(o.action.path) for o in group)) > 1]
            if "routes" not in SNAP and pairs:
                SNAP["routes"] = (controller, view, options, pairs[0])
            if len(SNAP) == 3:
                break
        SNAP["momentum"] = first_state(3, lambda v: (v["pending"] or {}).get("kind") == "momentum_move")
    return SNAP


class Recorder(object):
    """替下界面里的某个函数（选择框……），记下每次调用的参数，并给出预设的回答。"""

    def __init__(self, answer=None) -> None:
        self.answer = answer
        self.calls = []  # type: List[tuple]

    def __call__(self, *args):
        self.calls.append(args)
        return self.answer


class BattleCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.window = make_window(self.folder.name)
        self.battle = self.window.battle
        self.window.stack.setCurrentWidget(self.battle)
        self.sent = []  # type: List
        self.battle.submitRequested.connect(self.sent.append)
        spin()

    def tearDown(self):
        self.window.close()
        spin()
        self.folder.cleanup()

    def show(self, name="action", interactive=True) -> Tuple[Dict[str, Any], List[CommandOption]]:
        _controller, view, options = snapshots()[name][:3]
        self.battle.set_view(view, options, interactive)
        spin()
        return view, options

    def button(self, name):
        return next(b for b, _owner in self.battle.action_bar.buttons() if b.objectName() == name)

    def click_tile(self, tile) -> None:
        events.click(self.battle.board, events.center(self.battle.board.tile_rect(tile)))

    def select(self, unit_id) -> None:
        unit = next(u for u in self.battle.board.model.units if u.unit_id == unit_id)
        self.click_tile(unit.position)
        self.assertEqual(self.battle.selected, unit_id)

    # ------------------------------------------------------------------ 情报手册
    def test_the_handbook_is_folded_away_until_the_top_bar_button_is_pressed(self):
        """规格书 §13：对局屏要有情报手册。它不是开发菜单功能——正式对战里也拿得到，按顶栏的按钮开 / 关。"""
        battle = self.battle
        self.assertTrue(battle.handbook.isHidden())
        self.assertFalse(battle.hud.handbook.isChecked())
        self.assertTrue(battle.hud.handbook.isEnabled())
        view, _options = self.show()
        self.assertEqual(battle.handbook.summary.text(), handbook_text.intel_summary(view))   # 收起着也跟着投影走
        self.assertIn("? 未知暗格", battle.legend.text())
        self.assertIn("生 生命反应", battle.legend.text())
        press(battle.hud.handbook)
        spin(0.1)
        self.assertEqual((battle.hud.handbook.isChecked(), battle.handbook.isVisible()), (True, True))
        self.assertIn("胜利条件", "\n".join(widget_texts(battle.handbook)))
        self.assertEqual(self.sent, [])                                   # 开 / 关手册不提交任何命令
        press(battle.hud.handbook)
        spin(0.1)
        self.assertEqual((battle.hud.handbook.isChecked(), battle.handbook.isHidden()), (False, True))
        battle.clear()
        self.assertEqual(battle.handbook.summary.text(), "")         # "你的情报"是这位玩家的私有信息：清屏时抹掉

    def test_font_sizes_come_from_the_stylesheet_so_they_survive_the_first_show(self):
        """全局样式表给每个控件都规定了字体：用 ``setFont`` 设的字体会在控件第一次显示时被它盖掉。
        所以日志的等宽字体、图例与手册的小字号都走样式表——窗口一打开就是它们，不是打开过一次设置才是。"""
        pixels = lambda widget: QFontInfo(widget.font()).pixelSize()      # 实际渲染用的像素字号
        points = lambda widget: QFontInfo(widget.font()).pointSizeF()     # 实际渲染用的磅值
        log = self.battle.log
        self.assertEqual((log.font().family(), pixels(log)), (theme.LOG_FONT_FAMILY, 10 + 6))
        for widget in (self.battle.legend, self.battle.handbook.summary,
                       self.battle.handbook.findChild(QLabel, "handbook_text")):
            # 样式表写的是 9pt；换算成整数字体像素再折回磅值会差一点（9.36），但不会到 10pt
            self.assertAlmostEqual(points(widget), 9.0, delta=0.5, msg=widget.objectName())
        self.assertGreater(points(self.battle.hud.turn), points(self.battle.legend))            # 普通文字比它大
        self.assertTrue(self.battle.handbook.summary.font().bold())
        self.assertFalse(self.battle.handbook.findChild(QLabel, "handbook_text").font().bold())
        self.assertTrue(self.battle.handbook.findChild(QLabel, "handbook_heading").font().bold())
        self.battle.apply_settings(Settings({"log_font_size": 13}))
        spin()
        self.assertEqual(pixels(log), 13 + 6)
        log.style().unpolish(log)                     # Qt 给控件重新套一遍样式表之后，字体还在
        log.style().polish(log)
        spin()
        self.assertEqual((log.font().family(), pixels(log)), (theme.LOG_FONT_FAMILY, 13 + 6))

    # ------------------------------------------------------------------ 列出合法行动
    def test_clicking_a_unit_lists_exactly_its_legal_actions_with_their_final_cost(self):
        view, options = self.show()
        battle = self.battle
        self.assertEqual(battle.viewer, int(view["meta"]["viewer"]))
        self.assertIsNone(battle.selected)
        self.assertTrue(all(owner is None for _button, owner in battle.action_bar.buttons()))   # 没选单位：只有玩家层面的行动
        self.assertTrue(battle.action_bar.end.isEnabled())
        unit_id = next(o.action.unit_id for o in options if o.action.unit_id is not None)
        self.select(unit_id)
        unit = vm.unit_of(view, unit_id)
        self.assertIn(unit["name"], battle.unit_panel.title.text())
        groups = {}  # type: Dict[Tuple[Any, Any], List[CommandOption]]
        for option in options:
            if option.action.unit_id == unit_id and option.action.kind != ActionKind.CHOOSE:
                skill = option.action.skill_id if option.action.kind == ActionKind.SKILL else None
                groups.setdefault((option.action.kind, skill), []).append(option)
        buttons = battle.action_bar.buttons()
        self.assertEqual(sorted(b.objectName() for b, owner in buttons if owner == unit_id),   # 这只单位的行动
                         sorted("action_%s%s" % (kind.name.lower(), "_" + skill if skill else "")
                                for kind, skill in groups))
        self.assertEqual(sorted(b.objectName() for b, owner in buttons if owner is None),     # 不归属单位的行动
                         sorted("action_%s" % o.action.kind.name.lower() for o in options
                                if o.action.unit_id is None and o.action.kind not in (ActionKind.END, ActionKind.CHOOSE)))
        for (kind, skill), group in groups.items():
            button = self.button("action_%s%s" % (kind.name.lower(), "_" + skill if skill else ""))
            self.assertEqual(button.text().split("\n"), [vm.option_title(group[0], view), vm.cost_text(group[0])])
            self.assertTrue(button.isEnabled())
        skills = dict((b.objectName(), b) for b in battle.unit_panel.findChildren(QPushButton))
        self.assertEqual(sorted(skills), sorted("skill_%s" % s["id"] for s in unit["skills"]))
        usable = set(o.action.skill_id for o in options if o.action.kind == ActionKind.SKILL)
        for name, button in skills.items():
            self.assertEqual(button.isEnabled(), name[len("skill_"):] in usable)   # 现在有合法命令的技能才能点

    def test_move_pick_a_tile_see_the_preview_and_confirm(self):
        view, options = self.show()
        battle = self.battle
        moves = [o for o in options if o.action.kind == ActionKind.MOVE]
        self.select(moves[0].action.unit_id)
        press(self.button("action_move"))
        self.assertEqual((battle.targeting.kind, battle.targeting.unit_id), (ActionKind.MOVE, moves[0].action.unit_id))
        tiles = battle.targeting_tiles()
        self.assertEqual(tiles, sorted(int(o.action.path[-1]) for o in moves))
        self.assertEqual(battle.board.highlights, dict((tile, "move") for tile in tiles))   # 合法的落点全部高亮
        wanted = next(o for o in moves if int(o.action.path[-1]) == tiles[-1])
        events.hover(battle.board, events.center(battle.board.tile_rect(tiles[-1])))
        self.assertTrue(battle.unit_panel.title.text().startswith("悬停预览："))            # 悬停：先看费用与说明
        self.assertIn(vm.cost_text(wanted), battle.unit_panel.title.text())
        start = vm.unit_of(view, wanted.action.unit_id)["position"]
        self.assertEqual(battle.board.paths, [[start] + [int(t) for t in wanted.action.path]])   # 走的路线画出来
        self.assertEqual(self.sent, [])
        self.click_tile(tiles[-1])
        self.assertIs(battle.pending, wanted)
        self.assertEqual(battle.bubble.text.text(), describe(wanted, view))                # 气泡里的字来自投影与命令
        self.click_tile(tiles[-1])                                                         # 再点一次同一格 = 确认
        self.assertEqual(self.sent, [wanted.action])
        self.assertEqual((battle.pending, battle.targeting, battle.interactive), (None, None, False))
        self.assertEqual((battle.bubble.isVisible(), battle.bubble.text.text()), (False, ""))
        self.assertEqual(battle.board.paths, [])

    def test_escape_cancel_and_right_click_back_out_without_submitting_anything(self):
        view, options = self.show()
        battle = self.battle
        move = next(o for o in options if o.action.kind == ActionKind.MOVE)
        target = int(move.action.path[-1])
        self.select(move.action.unit_id)
        press(self.button("action_move"))
        self.assertIsNotNone(battle.targeting)
        events.key(battle, Qt.Key_Escape)                      # Esc：退出选目标，单位还选着
        self.assertEqual((battle.targeting, battle.selected), (None, move.action.unit_id))
        press(self.button("action_move"))
        self.click_tile(target)
        self.assertIsNotNone(battle.pending)
        press(battle.bubble.cancel)                            # 气泡上的"取消"：回到选目标
        self.assertEqual((battle.pending, battle.targeting is not None), (None, True))
        self.click_tile(target)
        events.click(battle.board, events.center(battle.board.tile_rect(target)), button=Qt.RightButton)   # 右键：最具体的一层退起
        self.assertEqual((battle.pending, battle.targeting is not None), (None, True))       # 气泡 → 回到选目标
        events.click(battle.board, events.center(battle.board.tile_rect(target)), button=Qt.RightButton)
        self.assertEqual((battle.pending, battle.targeting, battle.selected),               # 再右键：退出选目标
                         (None, None, move.action.unit_id))
        events.click(battle.board, events.center(battle.board.tile_rect(target)), button=Qt.RightButton)
        self.assertEqual((battle.pending, battle.targeting, battle.selected), (None, None, None))   # 第三次：取消选中
        self.assertTrue(battle.interactive)
        self.assertEqual(battle.board.highlights, {})
        self.assertEqual(self.sent, [])

    def test_ending_the_turn_asks_first_while_ap_is_left(self):
        view, options = self.show()
        battle = self.battle
        end = next(o for o in options if o.action.kind == ActionKind.END)
        self.assertGreater(int(view["you"]["ap"]), 0)
        press(battle.action_bar.end)
        self.assertIs(battle.pending, end)
        self.assertIn("还剩 %d AP" % int(view["you"]["ap"]), battle.bubble.text.text())
        press(battle.bubble.cancel)
        self.assertEqual(self.sent, [])
        press(battle.action_bar.end)
        press(battle.bubble.ok)
        self.assertEqual(self.sent, [end.action])

    # ------------------------------------------------------------------ 只看不动的几种状态
    def test_while_it_is_not_your_turn_you_can_look_but_nothing_can_be_submitted(self):
        _view, _options = self.show(interactive=False)
        battle = self.battle
        self.assertFalse(battle.action_bar.end.isEnabled())
        self.assertTrue(all(not button.isEnabled() for button, _owner in battle.action_bar.buttons()))
        unit_id = next(o.action.unit_id for o in _options if o.action.kind == ActionKind.MOVE)
        self.select(unit_id)                                   # 可以看它的面板
        self.assertTrue(all(not button.isEnabled() for button, _owner in battle.action_bar.buttons()))
        press(self.button("action_move"))                      # 按钮是灰的：不进入选目标，也不弹气泡
        self.assertEqual((battle.targeting, battle.pending), (None, None))
        press(battle.action_bar.end)
        self.assertEqual((battle.pending, self.sent), (None, []))

    def test_a_tile_that_can_be_reached_in_several_ways_asks_which_way(self):
        view, options = self.show("routes")[:2]
        short, long = snapshots()["routes"][3]
        battle = self.battle
        target = int(short.action.target_tile)
        picked = Recorder(len([o for o in options if o.action.kind == ActionKind.MOVE_EXPLORE and o.action.target_tile == target]) - 1)
        self.battle.pick = picked
        self.select(short.action.unit_id)
        press(self.button("action_move_explore"))
        self.click_tile(target)
        self.assertEqual(len(picked.calls), 1)
        title, lines, name, parent = picked.calls[0]
        self.assertEqual((title, name, parent), ("这一格有几种做法", "pick_target", battle))
        self.assertEqual(len(lines), len([o for o in options if o.action.kind == ActionKind.MOVE_EXPLORE and o.action.target_tile == target]))
        for line in lines:
            self.assertIn("路线", line)                        # 每一条都写明先走到哪儿、花多少
        self.assertIs(battle.pending, long)                    # 选了最后一条：气泡里就是那条命令
        self.assertEqual(battle.bubble.text.text(), describe(long, view))
        press(battle.bubble.cancel)
        picked.answer, picked.calls = None, []
        press(self.button("action_move_explore"))
        self.click_tile(target)
        self.assertEqual((len(picked.calls), battle.pending), (1, None))   # 取消：不提交，也还留在选目标
        self.assertIsNotNone(battle.targeting)
        self.assertEqual(self.sent, [])

    def test_an_augment_choice_opens_the_dialog_and_submits_exactly_what_it_returns(self):
        _controller, view, options = snapshots()["augment"]
        battle = self.battle
        choose = Recorder(next(o for o in options if o.action.kind == ActionKind.CHOOSE))
        battle.choose = choose
        battle.set_view(view, options, True)
        spin()
        self.assertEqual(battle.viewer, int(view["meta"]["viewer"]))
        self.assertFalse(battle.choice_button.isVisible())
        self.assertFalse(battle.action_bar.end.isEnabled())    # 强化三选一的时候没有"结束轮次"
        title, candidates, listed, unit_texts, parent = choose.calls[0]
        self.assertEqual(len(choose.calls), 1)
        self.assertEqual((title, candidates, listed, parent),
                         ("第 %d 轮强化：三选一" % int(view["meta"]["round"]), view["augment"]["candidates"],
                          [o for o in options if o.action.kind == ActionKind.CHOOSE], battle))
        self.assertEqual(unit_texts, vm.unit_texts(view))
        self.assertEqual(self.sent, [choose.answer.action])

    def test_when_the_dialog_comes_back_empty_a_button_reopens_it(self):
        _controller, view, options = snapshots()["augment"]
        battle = self.battle
        choose = Recorder(None)
        battle.choose = choose
        battle.set_view(view, options, True)
        spin()
        self.assertEqual((self.sent, battle.interactive), ([], True))
        self.assertEqual((battle.choice_button.isVisible(), battle.choice_button.text()), (True, "做出选择"))
        choose.answer = next(o for o in options if o.action.kind == ActionKind.CHOOSE)
        press(battle.choice_button)
        self.assertEqual((len(choose.calls), self.sent), (2, [choose.answer.action]))
        self.assertEqual((battle.choice_button.isVisible(), battle.interactive), (False, False))   # 提交后锁住，等下一份投影

    def test_battle_momentum_offers_the_free_move_or_skipping_it(self):
        view, options = self.show("momentum")
        battle = self.battle
        tile, wanted = sorted(battle.momentum.items())[0]
        skip = next(o for o in options if list(o.action.choice_ids) == ["skip"])
        self.assertEqual(battle.targeting_tiles(), sorted(battle.momentum))
        self.assertEqual(battle.board.highlights, dict((t, "move") for t in battle.momentum))
        self.assertEqual((battle.choice_button.isVisible(), battle.choice_button.text()), (True, "跳过免费移动"))
        self.assertIn("战斗惯性", battle.hint.text())
        self.click_tile(tile)
        self.assertIs(battle.pending, wanted)
        self.assertIn("战斗惯性", battle.bubble.text.text())
        events.key(battle.bubble, Qt.Key_Return)
        self.assertEqual(self.sent, [wanted.action])
        self.assertEqual((battle.momentum, battle.pending), ({}, None))
        battle.set_view(view, options, True)
        spin()
        press(battle.choice_button)
        self.assertIs(battle.pending, skip)
        self.assertEqual(battle.bubble.text.text(), describe(skip, view))

    # ------------------------------------------------------------------ 手牌、开发菜单、设置、清屏
    def test_hand_cards_are_buttons_that_only_offer_their_own_legal_uses(self):
        view, options = self.show()
        battle = self.battle
        hand = view["you"]["hand"]
        self.assertTrue(hand)
        self.assertEqual([button.text().split("\n")[0] for button in battle.hand.buttons()], [card["name"] for card in hand])
        self.assertIn("手牌 %d/%d" % (len(hand), int(view["meta"]["hand_limit"])), battle.hand.resources.text())
        rules = registry()
        for card, button in zip(hand, battle.hand.buttons()):
            self.assertEqual(button.toolTip(), vm.card_text(card))      # 悬停一张牌：种类 + 这张牌是做什么的
            self.assertTrue(button.toolTip().startswith("种类：%s\n%s" % (vm.CARD_KIND_NAMES[card["kind"]],
                                                                      rules.cards[card["id"]].desc)))
        picked = Recorder(0)
        battle.pick = picked
        uses_of = ("PLAY_CARD", "LEARN", "DISCARD_FOR_ENERGY")
        for card, button in zip(hand, battle.hand.buttons()):
            uses = [o for o in options if o.action.card_instance_id == card["instance"] and o.action.kind.name in uses_of]
            calls = len(picked.calls)
            button.click()
            if len(uses) == 1:
                self.assertIs(battle.pending, uses[0])                  # 只有一种用法：直接进确认气泡
                shown = battle.bubble.text.text()
                self.assertEqual(shown, describe(uses[0], view))
                note = (battle_text.DISCARD_NOTE if uses[0].action.kind == ActionKind.DISCARD_FOR_ENERGY
                        else rules.cards[card["id"]].desc)
                self.assertIn("\n%s" % note, shown)                     # 气泡里写着这张牌是做什么的
            elif uses:
                self.assertEqual((len(picked.calls), picked.calls[-1][0], picked.calls[-1][2]),
                                 (calls + 1, "用「%s」：选一种用法" % card["name"], "pick_card"))
                self.assertIs(battle.pending, uses[0])
            else:
                self.assertEqual((battle.pending, len(picked.calls)), (None, calls))   # 现在用不了的牌：点了没反应
            battle.cancel()

    def test_hovering_a_tile_with_a_dormant_partner_says_so_in_chinese(self):
        view, _options = self.show()
        battle = self.battle
        tile = next(i for i in view["tiles"] if i["own_unit"] is not None and i["occupant"] is None)
        unit = next(u for u in view["own_units"] if u["id"] == tile["own_unit"])
        self.assertEqual(unit["life"], "DORMANT")
        events.hover(battle.board, events.center(battle.board.tile_rect(tile["id"])))
        self.assertIn("己方：%s（休眠）" % unit["name"], battle.unit_panel.body.text())   # 不是投影里的 "DORMANT"

    def test_the_idle_panel_lists_the_players_own_augments_and_link(self):
        """没选单位、也没悬停时，单位面板摆出这位玩家自己的强化与链接（名字、说明、指定给了谁）——
        选过之后随时能回看。顶栏里双方的强化个数与"已链接"是公开信息。"""
        battle = self.battle
        self.show()
        self.assertEqual((battle.selected, battle.hover), (None, None))
        self.assertEqual(battle.unit_panel.title.text(), "你的强化与链接")
        self.assertEqual(battle.unit_panel.body.text(), "还没有强化。第 2、5、8 轮开始时各三选一，探索裂隙也能获得。")
        rich, options = first_state(24, lambda v: len(v["you"]["augments"]) >= 2 and v["you"]["fusion"] is not None,
                                    script=CuriousAgent(), factory=CuriousAgent)[1:]
        battle.set_view(rich, options, False)
        lines = vm.own_powers_lines(rich)
        self.assertGreaterEqual(len(lines), 3)
        self.assertIn("链接「", lines[-1])
        self.assertEqual(battle.unit_panel.body.text(), "\n".join(lines))
        own, other = (battle.hud.blue, battle.hud.red) if int(rich["meta"]["viewer"]) == 0 else (battle.hud.red, battle.hud.blue)
        self.assertTrue(own.text().endswith(vm.public_powers(rich["you"])), own.text())
        self.assertTrue(other.text().endswith(vm.public_powers(rich["opponent"])), other.text())
        unit_id = next(u["id"] for u in rich["own_units"] if u["position"] is not None and u["life"] == "ACTIVE")
        self.select(unit_id)                                       # 选了一只单位：面板换成这只单位
        self.assertNotEqual(battle.unit_panel.title.text(), "你的强化与链接")
        battle.cancel()
        battle.board.hoverLeft.emit()                              # 取消选择、鼠标离开棋盘：又回到"你的强化与链接"
        self.assertEqual(battle.unit_panel.title.text(), "你的强化与链接")
        battle.clear()
        self.assertEqual((battle.unit_panel.title.text(), battle.unit_panel.body.text()), ("", ""))   # 私有信息：清屏时抹掉

    def test_developer_controls_and_settings(self):
        controller, _view, _options = snapshots()["action"]
        self.show()
        battle = self.battle
        self.assertFalse(battle.export.isVisible() or battle.debug.isVisible())     # 导出回放、全图调试属于开发菜单
        battle.set_developer(True)
        spin()
        self.assertTrue(battle.export.isVisible() and battle.debug.isVisible())
        battle.set_debug_view(build_spectator_view(controller.engine.state, registry()))
        self.assertTrue(battle.board.debug_labels)                                   # 暗格里的真实内容标了出来
        battle.set_debug_view(None)
        self.assertEqual((battle.board.debug_labels, battle.board.debug_units), ({}, []))
        battle.apply_settings(Settings({"animations": False, "show_coordinates": False, "log_font_size": 12}))
        self.assertEqual((battle.animator.enabled, battle.board.show_coordinates), (False, False))

    def test_clear_leaves_nothing_of_the_previous_viewer(self):
        pristine = widget_texts(self.battle)
        view, options = self.show()
        battle = self.battle
        move = next(o for o in options if o.action.kind == ActionKind.MOVE)
        self.select(move.action.unit_id)
        press(self.button("action_move"))
        self.click_tile(int(move.action.path[-1]))
        battle.log.append(["一行只属于这位玩家的日志"])
        self.assertIsNotNone(battle.pending)
        self.assertTrue(battle.hand.buttons() and battle.action_bar.buttons() and battle.board.model.units)
        battle.clear()
        self.assertEqual((battle.view, battle.viewer, battle.selected, battle.targeting, battle.pending, battle.hover,
                          battle.interactive, battle.momentum, battle.options),
                         (None, None, None, None, None, None, False, {}, []))
        self.assertEqual((battle.hand.buttons(), battle.action_bar.buttons(), battle.board.model.tiles,
                          battle.board.model.units, battle.board.highlights, battle.board.paths), ([], [], [], [], {}, []))
        self.assertIsNone(battle.board._ground_cache)                                # 地形层的缓存图上画着他的情报标记
        self.assertEqual((battle.log.toPlainText(), battle.bubble.text.text()), ("", ""))
        self.assertEqual(widget_texts(battle), pristine)                             # 整屏的文字回到从没显示过对局的样子


if __name__ == "__main__":
    unittest.main()
