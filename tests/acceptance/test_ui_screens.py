"""M4 选秀屏与部署屏：开局两个阶段在真实投影上的操作与保密。

- 选秀：12 张槽卡、顺序条、明牌 / 暗牌；暗牌的身份选中后只向本人揭示，本人点了"知道了"才往下走
- 部署：起点 → 潜伏伙伴 → 它的位置 → 确认；右键一步步退；提交之后只能等
"""

import tempfile
import unittest
from typing import Any, Dict, List, Tuple

from PyQt5.QtCore import Qt

from nexus.ai.rule_agent import RuleAgent
from nexus.app.match_controller import ControllerState as S, MatchController
from nexus.core.actions import ActionKind
from nexus.core.enums import Phase
from tests.acceptance.test_m4_app import SCRIPT, turn
from tests.helpers import registry
from tests.ui_helpers import events, make_window, press, spin, widget_texts

State = Tuple[Dict[str, Any], List]


class ScreenCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.window = make_window(self.folder.name)
        self.sent = []  # type: List
        self.done = []  # type: List
        spin()

    def tearDown(self):
        self.window.close()
        spin()
        self.folder.cleanup()

    def host(self, screen):
        self.window.stack.setCurrentWidget(screen)
        screen.submitRequested.connect(self.sent.append)
        screen.presentationDone.connect(lambda: self.done.append(True))
        return screen


def hotseat_until(phase: Phase, done=None) -> MatchController:
    """热座对局走到"轮到某位人类、阶段是 phase、done(controller) 也成立"为止。"""
    controller = MatchController(registry(), RuleAgent)
    controller.new_game(5)
    for _step in range(2000):
        if controller.state == S.ACTING and controller.engine.state.phase == phase and (done is None or done(controller)):
            return controller
        turn(controller, SCRIPT)
    raise AssertionError("这一局里没有走到要找的 %s 阶段" % phase.name)


def draft_states():
    """(轮到蓝方选、场上还有没被选走的暗牌 时的投影与命令, 他选了一张暗牌之后的投影 / 事件 / 揭示)。"""
    controller = hotseat_until(Phase.DRAFT, lambda c: any(not s.is_open and s.owner is None for s in c.engine.state.draft.slots))
    view, options = controller.view(), controller.options()
    hidden = next(int(o.action.payload["slot"]) for o in options
                  if not controller.engine.state.draft.slots[int(o.action.payload["slot"])].is_open)
    controller.submit(next(o.action for o in options if int(o.action.payload["slot"]) == hidden))
    assert controller.state == S.HANDOFF and controller.handoff_reveal          # 暗牌的身份：先交接，再只给本人看
    controller.confirm_handoff()
    assert controller.state == S.PRESENTING and controller.reveal is not None
    return (view, options), (controller.view(), list(controller.events), controller.reveal)


def deploy_state(submitted=False):
    """部署阶段轮到蓝方时的 (投影, 合法命令)；``submitted``：他提交之后、等对方时的投影。"""
    controller = hotseat_until(Phase.DEPLOY)
    view, options = controller.view(), controller.options()
    if not submitted:
        return view, options
    deploy = view["deploy"]
    payload = next(o.action.payload for o in options
                   if int(o.action.payload["initial_tile"]) == deploy["start_tiles"][0])
    controller.submit(next(o.action for o in options if o.action.payload == payload))
    assert controller.view()["deploy"]["submitted"]
    return controller.view(), controller.options()


class TestDraftScreen(ScreenCase):
    def test_twelve_cards_the_turn_order_and_whose_picks_are_visible(self):
        draft = self.host(self.window.draft)
        view, options = draft_states()[0]
        draft.set_view(view, options, True)
        viewer = int(view["meta"]["viewer"])
        self.assertEqual(len(draft.cards), 12)
        self.assertIn("选秀 · 第 %d / 12 手 · 轮到 %s" % (view["draft"]["index"] + 1, "蓝方" if viewer == 0 else "红方"),
                      draft.title.text())
        self.assertEqual("".join(cell.text() for cell in draft.order_labels), "蓝红红蓝蓝红红蓝蓝红红蓝")
        texts = "\n".join(widget_texts(draft))
        for slot in view["draft"]["slots"]:
            card = draft.cards[int(slot["unit_id"])]
            self.assertEqual(card.pickable, slot["owner"] is None)                   # 选走的卡不能再点
            if slot["species_id"] is None:                                           # 别人选的暗牌：这里只有"？"
                self.assertIn("？ 暗牌", card.name.text())
                self.assertTrue(card.icon.pixmap() is None or card.icon.pixmap().isNull())      # 没有图标：图标会暴露身份
                self.assertEqual(card.skills.text(), "选中后只有你知道它是谁")
            else:
                self.assertIn(slot["name"], card.name.text())
                self.assertIn("HP %d" % slot["stats"]["hp"], card.stats.text())
        for unit_id in view["draft"]["your_picks"]:
            slot = view["draft"]["slots"][unit_id]
            self.assertIn(slot["name"], draft.mine.text())                           # 自己选的（哪怕是暗牌）看得到名字
            if not slot["is_open"]:
                self.assertNotIn(slot["name"], draft.theirs.text())
        self.assertNotIn("<b>你选中了", texts)

    def test_pick_a_card_and_confirm(self):
        draft = self.host(self.window.draft)
        before, after = draft_states()
        view, options = before
        draft.set_view(view, options, True)
        slot = int(after[2]["unit_id"])                       # 那张暗牌（之后会被选走）
        wanted = next(o.action for o in options if int(o.action.payload["slot"]) == slot)
        self.assertFalse(draft.confirm.isEnabled())
        events.click(draft.cards[slot], draft.cards[slot].rect().center())
        self.assertEqual(draft.selected, slot)
        self.assertTrue(draft.confirm.isEnabled())
        events.click(draft.cards[slot], draft.cards[slot].rect().center())           # 再点一次：取消选中
        self.assertEqual((draft.selected, draft.confirm.isEnabled()), (None, False))
        events.click(draft.cards[slot], draft.cards[slot].rect().center())
        press(draft.confirm)
        self.assertEqual(self.sent, [wanted])
        self.assertFalse(draft.interactive)
        draft.set_view(after[0], [], True)                     # 选完之后：这张卡归他了，点不动
        self.assertFalse(draft.cards[slot].pickable)
        self.assertIn("已选", draft.cards[slot].owner.text())
        events.click(draft.cards[slot], draft.cards[slot].rect().center())
        self.assertIsNone(draft.selected)

    def test_a_new_view_forgets_the_previous_selection(self):
        """同一位玩家连着选两次（快速交接）：上一次选中的卡不能留着，否则第二次一点就成了"选了又取消"。"""
        draft = self.host(self.window.draft)
        view, options = draft_states()[0]
        draft.set_view(view, options, True)
        slot = next(int(o.action.payload["slot"]) for o in options if o.action.kind == ActionKind.DRAFT_PICK)
        events.click(draft.cards[slot], draft.cards[slot].rect().center())
        self.assertEqual(draft.selected, slot)
        draft.set_view(view, options, True)
        self.assertEqual((draft.selected, draft.confirm.isEnabled()), (None, False))

    def test_a_hidden_pick_is_shown_to_its_owner_until_he_acknowledges(self):
        draft = self.host(self.window.draft)
        before, after = draft_states()
        draft.set_view(before[0], before[1], True)
        draft.set_view(after[0], [], False)
        reveal = after[2]
        draft.present(after[1], reveal)
        self.assertIn("<b>你选中了 %s</b>" % reveal["name"], draft.reveal.text())
        self.assertIn("HP %d" % reveal["stats"]["hp"], draft.reveal.text())
        self.assertEqual((draft.reveal_ok.isVisible(), self.done), (True, []))      # 本人点了"知道了"才往下走
        self.assertEqual(draft.log.toPlainText().splitlines(), [ev.text for ev in after[1]])
        draft.reveal_ok.click()
        self.assertEqual(self.done, [True])
        draft.clear()                                                               # 交接之前：暗牌的身份、日志都不能留
        self.assertEqual((draft.reveal.text(), draft.log.toPlainText(), draft.view), ("", "", None))
        self.assertNotIn(reveal["name"], "\n".join(widget_texts(draft)))

    def test_an_open_pick_is_presented_and_done_straight_away(self):
        draft = self.host(self.window.draft)
        draft.set_view(*draft_states()[0][:2], True)
        draft.present(draft_states()[1][1], None)                                  # 明牌没有要私下揭示的
        self.assertEqual((draft.reveal.isHidden(), draft.reveal_ok.isHidden(), self.done), (True, True, [True]))


class TestDeployScreen(ScreenCase):
    def click_tile(self, tile, button=None):
        point = events.center(self.window.deploy.board.tile_rect(tile))
        events.click(self.window.deploy.board, point) if button is None else events.click(
            self.window.deploy.board, point, button=button)

    def place_all(self):
        """按界面走完部署的三步，返回 (投影, 起点, 潜伏伙伴, 它的位置)。"""
        deploy = self.host(self.window.deploy)
        view, options = deploy_state()
        deploy.set_view(view, options, True)
        info = view["deploy"]
        starts = [int(t) for t in info["start_tiles"]]
        start = starts[0]
        self.click_tile(start)
        item = deploy.units.item(1)
        unit = int(item.data(Qt.UserRole))
        events.click(deploy.units.viewport(), deploy.units.visualItemRect(item).center())
        limit = int(info["ambush_max_distance"])
        tile = next(t for t in starts if t != start and abs(t % 9 - start % 9) + abs(t // 9 - start // 9) <= limit)
        self.click_tile(tile)
        return view, start, unit, tile

    def test_start_ambush_partner_its_tile_then_confirm(self):
        deploy = self.host(self.window.deploy)
        view, options = deploy_state()
        deploy.set_view(view, options, True)
        info = view["deploy"]
        starts = [int(t) for t in info["start_tiles"]]
        initial = next(u["name"] for u in view["own_units"] if u["id"] == info["initial_unit_id"])
        self.assertIn("第 1 步", deploy.step.text())
        self.assertIn(initial, deploy.step.text())
        self.assertEqual(deploy.board.dimmed, set())                                 # 地形保持公开亮度：不再整片调暗
        self.assertEqual(sorted(t for t, kind in deploy.board.highlights.items() if kind == "deploy"), starts)
        self.assertFalse(deploy.confirm.isEnabled())
        other = next(t for t in range(81) if t not in starts)
        self.click_tile(other)                                                       # 不在可部署的格上：点不动
        self.assertIsNone(deploy.start)
        start = starts[3]
        self.click_tile(start)
        self.assertEqual(deploy.start, start)
        self.assertIn("第 2 步", deploy.step.text())
        self.assertEqual(deploy.units.count(), len(view["own_units"]) - 1)           # 初始伙伴以外的五只
        self.assertNotIn(initial, [deploy.units.item(i).text().split("\n")[0] for i in range(deploy.units.count())])
        item = deploy.units.item(2)
        unit = int(item.data(Qt.UserRole))
        events.click(deploy.units.viewport(), deploy.units.visualItemRect(item).center())
        self.assertEqual(deploy.unit, unit)
        self.assertIn("第 3 步", deploy.step.text())
        limit = int(info["ambush_max_distance"])
        near = [t for t in starts if t != start and abs(t % 9 - start % 9) + abs(t // 9 - start // 9) <= limit]
        far = next(t for t in starts if t != start and t not in near)
        self.assertEqual(sorted(t for t, kind in deploy.board.highlights.items() if kind == "deploy"), near)
        self.assertEqual(deploy.board.highlights[start], "start")                    # 起点：金色描边
        self.click_tile(far)                                                         # 离起点太远：点不动
        self.assertIsNone(deploy.tile)
        self.click_tile(near[0])
        self.assertEqual(deploy.tile, near[0])
        self.assertTrue(deploy.confirm.isEnabled())
        press(deploy.confirm)
        wanted = next(o.action for o in options if (int(o.action.payload["initial_tile"]), int(o.action.payload["ambush_unit_id"]),
                                                    int(o.action.payload["ambush_tile"])) == (start, unit, near[0]))
        self.assertEqual(self.sent, [wanted])
        self.assertFalse(deploy.interactive)

    def test_right_click_steps_back_one_step_at_a_time(self):
        deploy = self.window.deploy
        self.place_all()
        self.click_tile(40, Qt.RightButton)
        self.assertEqual((deploy.tile, deploy.unit, deploy.start), (None, deploy.unit, deploy.start))
        self.assertFalse(deploy.confirm.isEnabled())
        self.click_tile(40, Qt.RightButton)
        self.assertEqual((deploy.tile, deploy.unit, deploy.units.currentRow(), deploy.start), (None, None, -1, deploy.start))
        self.click_tile(40, Qt.RightButton)
        self.assertEqual((deploy.tile, deploy.unit, deploy.start), (None, None, None))
        self.click_tile(40, Qt.RightButton)                                           # 已经退到底了
        self.assertIsNone(deploy.start)
        self.assertEqual(self.sent, [])

    def test_after_submitting_it_only_waits(self):
        deploy = self.host(self.window.deploy)
        waiting, options = deploy_state(submitted=True)
        deploy.set_view(waiting, options, True)
        self.assertIn("你已提交部署", deploy.step.text())
        self.assertEqual((deploy.board.dimmed, deploy.confirm.isEnabled()), (set(), False))
        self.click_tile(int(waiting["deploy"]["start_tiles"][0]))
        self.assertEqual((deploy.start, self.sent), (None, []))

    def test_clear_forgets_where_the_ambush_partner_was_going_to_go(self):
        deploy = self.window.deploy
        _view, start, unit, tile = self.place_all()
        deploy.log.append(["潜伏伙伴的位置只有我自己知道"])
        deploy.clear()
        self.assertEqual((deploy.start, deploy.unit, deploy.tile, deploy.view, deploy.interactive), (None, None, None, None, False))
        self.assertEqual((deploy.units.count(), deploy.log.toPlainText(), deploy.board.model.tiles), (0, "", []))


if __name__ == "__main__":
    unittest.main()
