"""M3 事件可见性与信息隔离：强化选择的秘密、待选择的归属、手牌 / 碎片 / 强化 / RP 的私密性。

- 每一个事件类型都有明确的渲染规则；没有规则的事件只给类型名，绝不带原始字段
- 成对状态对照（T09 的做法）：只改动"对手的私有状态"或"自己看不见的东西"，玩家面前的一切不变
- 泄露检查器对 M3 的新事件同样不是摆设
- 随机对局回归：另含两局"宣言 → 维持 / 取消 → 仪式结束"的整局逐事件泄露检查
"""

import importlib.util
import os
import re
import unittest

from nexus.app.match_controller import ControllerState as S, MatchController
from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.engine.render import RULES, _render
from nexus.core.engine.render_util import TYPE_TEXT, type_text
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ContentKind, ElementType, Phase
from nexus.core.events import Ev, GameEvent, ViewerEvent
from tests.helpers import CuriousAgent, Harness, duel, registry

E3, E4, D3, F3 = tile_id(4, 2), tile_id(4, 3), tile_id(3, 2), tile_id(5, 2)
C3, H3 = tile_id(2, 2), tile_id(7, 2)
FAR = tile_id(8, 6)


def _load_smoke_tool():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "tools", "random_smoke.py")
    spec = importlib.util.spec_from_file_location("random_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reach_choice(h, round_no=2):
    h.auto_choices = False
    h.set_round(round_no - 1)
    h.pass_round()
    assert h.state.phase == Phase.AUGMENT_CHOICE


def choose(h, player, augment_id, units=(), route="augment"):
    return h.action(player, ActionKind.CHOOSE, route=route,
                    choice_ids=[augment_id] + ["unit:%d" % uid for uid in units])


class TestEveryEventHasARenderRule(unittest.TestCase):
    def test_every_event_kind_has_an_explicit_rule_and_nothing_else_does(self):
        kinds = [getattr(Ev, name) for name in Ev.ALL]
        self.assertEqual(sorted(RULES), sorted(kinds))
        self.assertEqual(len(set(kinds)), len(kinds))                    # 事件类型名不重复

    def test_an_event_without_a_rule_carries_no_data(self):
        h = Harness(3).arena()
        raw = GameEvent(seq=1, kind="not_a_real_event", actor=0, origin_action_id=1,
                        data={"secret": "must not leak", "unit_id": 0})
        for viewer in (0, 1):
            shown = _render(h.state, h.registry, viewer, raw)
            self.assertEqual((shown.kind, shown.data), ("not_a_real_event", {}))


class TestAugmentChoiceIsSecret(unittest.TestCase):
    def test_the_opponents_candidates_and_choice_never_show(self):
        h = Harness(5).arena()
        reach_choice(h)
        mine, theirs = h.state.augment.candidates
        action = h.first_legal(0, ActionKind.CHOOSE)
        other = next(a for a in h.registry.augment_ids_by_tier["normal"] if a not in theirs and a not in mine)
        state = h.state.augment
        state.candidates[1] = list(reversed(theirs))
        state.candidates[1][0] = other                                   # 对手拿到完全不同的候选
        h.act(action)
        self.assertEqual((h.state.phase, h.legal(0)), (Phase.AUGMENT_CHOICE, []))   # 已经选过
        state.chosen[1] = {"id": theirs[0], "units": []}
        before = (h.dumps(h.view(0)), [a.to_dict() for a in h.legal(0)])
        self.assertTrue(h.view(0)["augment"]["opponent_chosen"])         # 只知道"对方已经选了"
        state.chosen[1] = {"id": other, "units": []}                     # 对手改选了别的：蓝方面前不变
        self.assertEqual((h.dumps(h.view(0)), [a.to_dict() for a in h.legal(0)]), before)
        view = h.dumps(h.view(0))
        self.assertEqual([c["id"] for c in h.view(0)["augment"]["candidates"]], mine)   # 自己的候选照常可见
        for picked in theirs + [other]:
            if picked not in mine:                                          # 与我的候选重合的，本来就在我眼前
                self.assertNotIn('"%s"' % picked, view)
                self.assertNotIn(h.registry.augments[picked].name, view)

    def test_my_candidates_do_not_leak_into_the_opponents_view(self):
        h = Harness(5).arena()
        reach_choice(h)
        mine = h.state.augment.candidates[0]
        red_view = h.dumps(h.view(1))
        for augment_id in mine:                                          # 双方各自抽候选，可能恰好重合
            if augment_id not in h.state.augment.candidates[1]:
                self.assertNotIn('"%s"' % augment_id, red_view)
                self.assertNotIn(h.registry.augments[augment_id].name, red_view)


class TestPendingChoiceBelongsToTheDecider(unittest.TestCase):
    def test_only_the_decider_sees_the_rift_candidates(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, FAR)
        h.auto_choices = False
        h.set_content(F3, ContentKind.RIFT)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual(h.state.phase, Phase.PENDING_CHOICE)
        before = (h.dumps(h.view(1)), [a.to_dict() for a in h.legal(1)])
        candidates = h.state.pending_choice.context["candidates"]
        self.assertEqual((before[1], h.view(1)["pending"]), ([], None))
        for augment_id in candidates:
            self.assertNotIn('"%s"' % augment_id, before[0])
        h.state.pending_choice.context["candidates"].reverse()         # 候选次序只对决策者有意义
        self.assertEqual((h.dumps(h.view(1)), [a.to_dict() for a in h.legal(1)]), before)
        picked = h.first_legal(0, ActionKind.CHOOSE, pred=lambda a: a.choice_ids != ["skip"])
        self.assertIn(picked.choice_ids[0], candidates)


class TestPrivateStateStaysPrivate(unittest.TestCase):
    def _duel(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, FAR)             # 对方看不见皮卡丘
        h.set_ap(0, 10)
        return h, pika, foe

    def test_hand_fragments_augments_xp_and_rp_are_private(self):
        h, pika, foe = self._duel()
        red_view = h.dumps(h.view(1))
        pika.xp, pika.rp = 7, 9
        h.state.players[0].fragments = 5
        hand = h.state.players[0].hand
        hand.reverse()                                                   # 手牌次序
        hand[0] = h.give_card(0, "rain_dance")                           # 手牌内容：换掉一张（张数不变）
        hand.pop()
        self.assertEqual((len(hand), h.dumps(h.view(1))), (4, red_view))
        h.add_augment(0, "first_strike")                                  # 强化：对手只知道数量
        h.add_augment(0, "weather_cycle")
        self.assertEqual(h.view(1)["opponent"]["augment_count"], 2)
        for augment_id in ("first_strike", "weather_cycle"):
            self.assertNotIn('"%s"' % augment_id, h.dumps(h.view(1)))
        with_augments = h.dumps(h.view(1))
        h.state.players[0].augments.reverse()
        h.state.players[0].augment_state["first_strike"] = 1             # 是否已触发也是私密的
        self.assertEqual(h.dumps(h.view(1)), with_augments)
        h.give_card(0, "rain_dance")                                     # 手牌数是公开的
        self.assertEqual(h.view(1)["opponent"]["hand_count"], len(h.state.players[0].hand))
        self.assertEqual(h.view(1)["opponent"]["hand_count"], 5)

    def test_only_the_public_lower_bound_of_rp_is_shown(self):
        h, pika, foe = self._duel()
        pika.rp = 9                                                      # 私下攒的 RP：对方一无所知
        seen = h.view(1)["opponent"]
        self.assertEqual(seen["rp_floor"], 0)
        self.assertEqual([key for key in seen if "rp" in key], ["rp_floor"])   # 与 RP 有关的只有这个下限
        pika.xp = 2
        h.give_fragments(0, 2)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        self.assertEqual((pika.rp, h.view(1)["opponent"]["rp_floor"]), (10, 0))   # 看不见的进化不公开

    def test_a_visible_evolution_raises_the_public_floor_by_one(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, E4)                # 面对面：红方看得见皮卡丘
        pika.xp = 2
        h.give_fragments(0, 2)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        self.assertEqual((pika.rp, h.view(1)["opponent"]["rp_floor"]), (1, 1))

    def test_queries_never_change_the_state(self):
        h, pika, foe = self._duel()
        h.add_augment(0, "first_strike")
        h.give_card(0, "potion")
        before = (state_hash(h.state), h.state.rng.state)
        for viewer in (0, 1):
            h.view(viewer)
            h.legal(viewer)
            h.engine.events_for(viewer)
        h.engine.preview(0, h.action(0, ActionKind.PLAY_CARD, unit_id=pika.id,
                                      card_instance_id=h.state.players[0].hand[-1]))
        self.assertEqual((state_hash(h.state), h.state.rng.state), before)


class TestLeakCheckerCoversTheNewEvents(unittest.TestCase):
    def test_unfiltered_rendering_of_m3_events_is_caught(self):
        smoke = _load_smoke_tool()
        h, pika, foe = duel("pikachu", "squirtle", E3, FAR)
        h.set_ap(0, 10)
        pika.hp, pika.xp = 2, 2
        h.give_fragments(0, 2)
        h.set_content(D3, ContentKind.FRAGMENT)
        evolve = h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu")
        potion = h.action(0, ActionKind.PLAY_CARD, unit_id=pika.id, card_instance_id=h.give_card(0, "potion"))
        explore = h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=D3)

        def unfiltered(state, registry, viewer, raw):
            return ViewerEvent(raw.kind, "", dict(raw.data))

        leaked = set()
        for command in (evolve, potion, explore):
            h.act_as(0, command)
            self.assertEqual(smoke.find_leaks(h.engine, 1), [])          # 正常渲染：对方什么都没多看到
            original, smoke._render = smoke._render, unfiltered          # 不过滤：检查器必须报出来
            try:
                leaked.update(problem[0] for problem in smoke.find_leaks(h.engine, 1))
            finally:
                smoke._render = original
        for kind in ("card_played", "evolved", "rp_gained", "hp_changed", "xp_gained"):
            self.assertIn(kind, leaked)

    def test_random_games_that_end_by_a_completed_declaration_leak_nothing(self):
        """纯随机对局总是走到第 12 轮评分，宣言这条路径在随机对局里从不出现。
        用冒烟工具的"进取"策略挑两局以仪式结束的 seed 放进回归：
        3173 = 宣言 → 中途取消 → 再次宣言 → 完成；3107 = 同一局里还有紧急唤醒与裂隙三选一。
        引擎的任何改动都可能让某个 seed 走向别处；若它不再以 RITUAL 结束，用
        `python tools/random_smoke.py 140 3100 greedy` 的"结束方式"统计另找 seed。"""
        smoke = _load_smoke_tool()
        registry = DataRegistry.load()
        for seed in (3173, 3107):
            with self.subTest(seed=seed):
                engine, steps, problems = smoke.play_random_game(registry, seed, policy="greedy")
                self.assertEqual(problems[:5], [])
                self.assertLess(steps, 3000)
                self.assertEqual((engine.state.phase.name, engine.state.result.reason), ("FINISHED", "RITUAL"),
                                 "这个 seed 不再以仪式结束：换一个")


class TestEventTextIsWrittenForPlayers(unittest.TestCase):
    """日志是写给人看的：事件文字与公共日志里不许出现内部名字（英文的属性名、行动名……）。
    以前这里会写出"敌方T1（FIGHTING·攻击）""（ROCK/GROUND·防御）""蓝方：guard"。"""
    WORD = re.compile(r"[A-Za-z]{3,}")          # HP / EP / XP / RP / AP / T1 这些缩写不在其列

    def test_an_enemy_is_described_with_chinese_type_and_role_names(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H3)           # 杰尼龟离得远：看不见
        h.set_dormant(squirt.id, F3)                                     # 藏进皮卡丘旁边的暗格
        h.set_actor(0)
        h.refresh_vision()
        for _ in range(2):                                               # 侦察两次：线索 → 识别（属性 / 定位）
            h.act(h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=F3))
            h.set_actor(0)
            h.set_ap(0, 9)
        self.assertEqual(h.texts_of(0)[-1], "侦察 F3：生命；发现敌方单位 T1（水·防御）")

        h, pika, squirt = duel("pikachu", "squirtle", C3, F3)           # 相距 3：出手之前互不知情
        h.act(h.action(0, ActionKind.SKILL, unit_id=pika.id, skill_id="thunder_shock", target_tile=F3))
        self.assertIn("对 敌方T1（水·防御） 造成 3 点伤害", h.texts_of(0))

    def test_guard_is_announced_once_by_its_chinese_name(self):
        h, riolu, squirt = duel("riolu", "squirtle", E3, F3)
        h.act(h.action(0, ActionKind.GUARD, unit_id=riolu.id))
        self.assertEqual((h.texts_of(0), h.texts_of(1)), (["蓝方：警戒"], ["蓝方：警戒"]))

    def test_type_text_names_every_element(self):
        self.assertEqual(type_text([ElementType.FIGHTING, ElementType.FLYING]), "格斗/飞行")
        self.assertEqual(type_text(["rock", "ground"]), "岩石/地面")
        self.assertEqual(type_text([]), "")
        self.assertEqual(type_text(["cosmic"]), "cosmic")                # 表里没有的属性原样写出
        self.assertEqual(set(TYPE_TEXT), set(t.name.lower() for t in ElementType))

    def test_two_whole_games_of_event_text_and_the_public_log_contain_no_english_word(self):
        words = set()
        for seed in (5, 24):
            controller = MatchController(registry(), lambda: CuriousAgent())   # 少见行动优先：警戒、探索都走得到
            controller.new_game(seed, ai_players=(0, 1))
            for _step in range(20000):
                self.assertEqual(controller.state, S.AI_TURN)
                controller.ai_step()
                for viewer in (0, 1):
                    words.update(self.WORD.findall(" ".join(ev.text for ev in controller.engine.events_for(viewer))))
                if controller.state == S.FINISHED:
                    break
            self.assertEqual(controller.engine.state.round, 12)
            words.update(self.WORD.findall(" ".join(entry.text for entry in controller.engine.state.log)))
        self.assertEqual(words, set())


if __name__ == "__main__":
    unittest.main()
