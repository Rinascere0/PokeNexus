"""M3 验收（强化效果）：除第六感、共同进退（见 test_m3_augments.py）之外的 16 个强化各自的效果。

每个强化都直接发给蓝方（绕过三选一），在干净场地上验证它的触发点、次数与数值。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.engine.viewutil import move_budget
from nexus.core.enums import ContentKind, FieldKind, Phase, StatusKind, Weather
from nexus.core.systems import augments, environment, status
from tests.helpers import Harness, duel

B4, C4, C5, G4, G5 = tile_id(1, 3), tile_id(2, 3), tile_id(2, 4), tile_id(6, 3), tile_id(6, 4)
E2, E3, E4, E5 = tile_id(4, 1), tile_id(4, 2), tile_id(4, 3), tile_id(4, 4)
D3, F3, G3 = tile_id(3, 2), tile_id(5, 2), tile_id(6, 2)
D2, F2, G2, H3 = tile_id(3, 1), tile_id(5, 1), tile_id(6, 1), tile_id(7, 2)
FAR = tile_id(8, 6)
AROUND = (E2, D3, E4, F3)                       # E3 的四邻


def table(blue="pikachu", red="squirtle", red_tile=FAR, ap=10, **duel_kwargs):
    h, unit, foe = duel(blue, red, E3, red_tile, **duel_kwargs)
    h.set_ap(0, ap)
    h.set_ap(1, ap)
    return h, unit, foe


def own_view(h, unit, player=0):
    return next(u for u in h.view(player)["own_units"] if u["id"] == unit.id)


def attack(h, player, unit, tile):
    return h.action(player, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile)


def skill(h, player, unit, skill_id, **kwargs):
    return h.action(player, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, **kwargs)


def play(h, unit, card):
    return h.action(0, ActionKind.PLAY_CARD, unit_id=None if unit is None else unit.id, card_instance_id=card)


def living(h, owner):
    return [u for u in h.state.units if u.owner == owner and not u.is_defeated]


class TestMovementAndResources(unittest.TestCase):
    def test_nimble_steps_adds_one_to_the_first_move_of_each_round(self):
        h, pika, foe = table()
        h.add_augment(0, "nimble_steps")
        self.assertEqual(move_budget(h.view(0), own_view(h, pika)), 4)       # MOV 3 + 1
        h.act_as(0, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E4]))
        self.assertEqual((h.state.players[0].ap, h.state.players[0].augment_state["nimble_steps"]), (9, 1))
        self.assertEqual(move_budget(h.view(0), own_view(h, pika)), 3)
        h.pass_round()
        self.assertEqual((move_budget(h.view(0), own_view(h, pika)), h.state.players[0].augment_state["nimble_steps"]),
                         (4, 0))

    def test_void_within_draws_a_card_for_every_two_empties_the_owner_clears(self):
        h, pika, foe = table(ap=20)                                      # 连续行动会累积疲劳
        h.add_augment(0, "void_within")
        player = h.state.players[0]
        for tile in AROUND + (D2, F2):
            h.set_content(tile, ContentKind.EMPTY)
        self.assertEqual(len(player.hand), 4)

        def explore(tile):
            h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=tile))

        explore(E2)
        self.assertEqual(len(player.hand), 4)                              # 第 1 个：不抽
        explore(D3)
        self.assertEqual(len(player.hand), 5)                              # 每累计 2 个抽 1 张
        drawn = h.events_of(0, "card_drawn")[0]
        self.assertEqual((drawn["player"], drawn["reason"]), (0, "void_within"))
        self.assertEqual(h.events_of(1, "card_drawn"), [])
        explore(E4)
        explore(F3)
        self.assertEqual(len(player.hand), 6)
        h.act_as(0, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E2]))   # E2 的另两个邻格 D2、F2
        explore(D2)
        self.assertEqual((len(player.hand), h.state.players[0].augment_state["void_within"]), (6, 5))
        before = (h.state.deck[-1], len(h.state.deck))
        explore(F2)                                                       # 第 6 个：满手，跳过且不动牌库顶
        self.assertEqual((len(player.hand), h.state.deck[-1], len(h.state.deck)), (6,) + before)
        h.pass_round()
        self.assertEqual(h.state.players[0].augment_state["void_within"], 6)   # 跨轮累计，不清零

    def test_an_empty_tile_cleared_by_walking_onto_it_counts_too(self):
        """规则书 §3.2 / R-22：走进自己确知为空的暗格，踏上即清理。对空无之中来说这同样是一次"清理空格"。"""
        h, pika, foe = table()
        h.add_augment(0, "void_within")
        player = h.state.players[0]
        for tile in (E4, E2):                                             # E3 的上、下两个邻格
            h.set_content(tile, ContentKind.EMPTY)
            for _ in range(2):
                h.act_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=tile))   # 侦察两次：确知为空
        self.assertEqual(int(player.augment_state.get("void_within", 0)), 0)   # 侦察不算清理
        h.act_as(0, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E4]))
        self.assertEqual((h.state.tiles[E4].cleared, player.augment_state["void_within"], len(player.hand)),
                         (True, 1, 4))
        h.act_as(0, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E3, E2]))   # 一次移动再清理一个
        self.assertEqual((h.state.tiles[E2].cleared, player.augment_state["void_within"], len(player.hand)),
                         (True, 2, 5))                                    # 每累计 2 个抽 1 张
        self.assertEqual(h.events_of(0, "card_drawn")[0]["reason"], "void_within")

    def test_resource_recycle_gives_a_fragment_for_the_first_consumable_each_round(self):
        h, pika, foe = table()
        h.add_augment(0, "resource_recycle")
        player = h.state.players[0]
        pika.hp = 1
        h.act_as(0, play(h, pika, h.give_card(0, "potion")))
        self.assertEqual((pika.hp, player.fragments), (4, 1))
        self.assertEqual(h.events_of(0, "fragment_gained"), [{"amount": 1, "player": 0, "reason": "resource_recycle"}])
        self.assertEqual(h.events_of(1, "fragment_gained"), [])
        h.act_as(0, play(h, pika, h.give_card(0, "potion")))
        h.act_as(0, play(h, None, h.give_card(0, "rain_dance")))          # 天气卡不是普通消耗道具
        self.assertEqual((pika.hp, player.fragments, h.state.weather), (6, 1, Weather.RAIN))
        h.pass_round()
        pika.hp = 2
        h.act_as(0, play(h, pika, h.give_card(0, "smoke_bomb")))          # 烟雾弹算；下一轮重新生效
        self.assertEqual((player.fragments, h.state.tiles[E3].field), (2, FieldKind.SMOKE))
        h.act_as(0, h.action(0, ActionKind.LEARN, unit_id=pika.id, card_instance_id=h.give_card(0, "tm_protect")))
        h.act_as(0, play(h, pika, h.give_card(0, "eviolite")))            # 学习机、辉石都不算
        self.assertEqual((player.fragments, pika.eviolite), (2, True))

    def test_weather_cycle_draws_a_card_for_the_first_weather_card_of_each_round(self):
        h, pika, foe = table()
        h.add_augment(0, "weather_cycle")
        player = h.state.players[0]
        del player.hand[:3]                                               # 手里只留 1 张：全程不触及手牌上限
        start = len(player.hand)
        h.act_as(0, play(h, None, h.give_card(0, "rain_dance")))
        self.assertEqual((len(player.hand), h.state.weather), (start + 1, Weather.RAIN))   # 用 1 抽 1：净 +1
        self.assertEqual(h.events_of(0, "card_drawn")[0]["reason"], "weather_cycle")
        h.act_as(0, play(h, None, h.give_card(0, "sunny_day")))
        self.assertEqual((len(player.hand), h.state.weather), (start + 1, Weather.SUN))   # 本轮第二次：只出不进
        h.pass_round()                                                    # 轮始免费抽 1 张
        self.assertEqual(len(player.hand), start + 2)
        h.act_as(0, play(h, None, h.give_card(0, "rain_dance")))
        self.assertEqual(len(player.hand), start + 3)                    # 下一轮的第一张天气卡又触发


class TestDefensive(unittest.TestCase):
    def test_grass_ambush_shields_a_unit_in_grass_before_the_first_hit_of_each_round(self):
        h, eevee, pika = table("eevee", "pikachu", red_tile=C4)
        h.set_active(eevee.id, B4)                                       # 草丛
        h.add_augment(0, "grass_ambush")

        def hit():
            return h.act_as(1, attack(h, 1, pika, B4))

        hit()
        self.assertEqual((eevee.hp, eevee.shield, pika.hp), (6, 0, 5))   # 2 点伤害被护盾吸收 1；伊布反击 1
        kinds = h.kinds_of(0)
        self.assertLess(kinds.index("augment_triggered"), kinds.index("shield_gained"))
        self.assertLess(kinds.index("shield_gained"), kinds.index("damage"))
        self.assertEqual(h.events_of(1, "augment_triggered"), [])         # 未触发的效果不公开；发动了也只给拥有者
        hit()
        self.assertEqual(eevee.hp, 4)                                     # 每轮只此一次
        h.pass_round()
        hit()
        self.assertEqual(eevee.hp, 3)
        h, eevee, pika = table("eevee", "pikachu", red_tile=F3)          # 平地上没有护盾
        h.add_augment(0, "grass_ambush")
        h.act_as(1, attack(h, 1, pika, E3))
        self.assertEqual((eevee.hp, h.events_of(0, "augment_triggered")), (5, []))

    def test_hold_ground_shields_each_unit_on_a_relic_once_per_round(self):
        h, eevee, pika = table("eevee", "pikachu", red_tile=C4)
        h.set_active(eevee.id, C5)                                       # 遗迹
        h.add_augment(0, "hold_ground")
        h.act_as(1, attack(h, 1, pika, C5))
        self.assertEqual((eevee.hp, eevee.hold_ground_used), (6, True))
        h.act_as(1, attack(h, 1, pika, C5))
        self.assertEqual(eevee.hp, 4)
        second = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, G5)
        striker = h.set_active(h.morph(h.dormant_of(1).id, "pikachu").id, G4)
        h.act_as(1, attack(h, 1, striker, G5))                           # 另一只单位在另一座遗迹上：各自一次
        self.assertEqual(second.hp, 6)
        h.pass_round()
        self.assertFalse(eevee.hold_ground_used)


class TestEnergyAndCosts(unittest.TestCase):
    def test_energy_reserve_raises_the_ep_cap_of_every_unit_including_later_awakened_ones(self):
        h = Harness(3).arena()
        h.add_augment(0, "energy_reserve")
        self.assertEqual([u.max_ep for u in living(h, 0)], [4] * 6)
        self.assertEqual([u.ep for u in h.state.units if u.owner == 0 and u.is_active], [2])   # 当前 EP 不变
        self.assertEqual({u.max_ep for u in h.state.units if u.owner == 1}, {3})
        partner = h.dormant_of(0)
        h.act(h.first_legal(0, ActionKind.AWAKEN))
        self.assertEqual((partner.life.name, partner.ep, partner.max_ep), ("ACTIVE", 2, 4))

    def test_little_giant_makes_the_first_skill_of_an_unevolved_unit_cheaper_each_round(self):
        h, pika, foe = table()
        h.add_augment(0, "little_giant")
        shock = skill(h, 0, pika, "thunder_shock", target_tile=G3)
        self.assertEqual(h.preview_as(0, shock)["ep"], 0)
        h.state.players[0].augment_state["little_giant"] = 1              # 本轮已经用过
        self.assertEqual(h.preview_as(0, shock)["ep"], 1)
        h.state.players[0].augment_state["little_giant"] = 0
        pika.stage = 1                                                   # 已进化的单位不享受
        self.assertEqual(h.preview_as(0, shock)["ep"], 1)
        pika.stage = 0
        status.apply(h.context(), pika, StatusKind.ELECTRIFIED)           # 感电 +1 之后再减
        self.assertEqual(h.preview_as(0, shock)["ep"], 1)

    def test_energy_surge_makes_the_first_damage_skill_of_each_round_cheaper(self):
        h, ralts, foe = table("ralts")
        h.learn(ralts.id, "protect")                                     # 非伤害技能，EP 1
        h.add_augment(0, "energy_surge")
        self.assertEqual(h.preview_as(0, skill(h, 0, ralts, "protect"))["ep"], 1)
        self.assertEqual(h.preview_as(0, skill(h, 0, ralts, "confusion", target_tile=F3))["ep"], 0)
        h.act_as(0, skill(h, 0, ralts, "confusion", target_tile=F3))
        self.assertEqual((ralts.ep, h.state.players[0].augment_state["energy_surge"]), (3, 1))
        self.assertEqual(h.preview_as(0, skill(h, 0, ralts, "confusion", target_tile=F3))["ep"], 1)
        h.pass_round()
        self.assertEqual(h.preview_as(0, skill(h, 0, ralts, "confusion", target_tile=F3))["ep"], 0)

    def test_lone_monarch_exempts_the_designated_units_third_action_from_fatigue(self):
        h, pika, foe = table()
        h.add_augment(0, "lone_monarch", [pika.id])
        self.assertEqual(h.state.players[0].augment_targets, {"lone_monarch": [pika.id]})
        for tile in AROUND + (G2, H3, G4):
            h.set_content(tile, ContentKind.EMPTY)
        costs = []
        for tile in AROUND:
            scout = h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=tile)
            costs.append(h.preview_as(0, scout)["ap"])
            h.act(scout)
        self.assertEqual(costs, [1, 1, 1, 2])                            # 第 3 次免疲劳，第 4 次照常 +1
        self.assertEqual(h.state.players[0].ap, 5)
        other = h.set_active(h.dormant_of(0).id, G3)                     # 没有被指定的单位
        costs = []
        for tile in (G2, H3, G4):
            scout = h.action(0, ActionKind.SCOUT, unit_id=other.id, target_tile=tile)
            costs.append(h.preview_as(0, scout)["ap"])
            h.act(scout)
        self.assertEqual(costs, [1, 1, 2])


class TestOffensive(unittest.TestCase):
    def test_first_strike_adds_one_to_the_first_hit_on_an_enemy_that_has_not_acted(self):
        h, pika, foe = table(red_tile=F3)
        h.add_augment(0, "first_strike")
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual((foe.hp, pika.hp), (7, 5))                      # 1 + 1 = 2；杰尼龟反击 1
        self.assertEqual(h.events_of(0, "damage")[0]["amount"], 2)
        self.assertEqual(h.events_of(1, "augment_triggered"), [])
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual(foe.hp, 6)                                      # 每轮只此一次
        h, pika, foe = table(red_tile=F3)
        h.add_augment(0, "first_strike")
        foe.active_action_count = 1                                      # 对手本轮已经行动过
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual(foe.hp, 8)
        h.pass_round()
        h.set_actor(0)
        h.act(attack(h, 0, pika, F3))
        self.assertEqual(foe.hp, 6)                                      # 下一轮重新生效

    def test_first_strike_applies_to_a_single_hit_of_an_area_skill(self):
        h, snorlax, eevee = table("snorlax", "eevee", red_tile=F3)
        ralts = h.set_active(h.morph(h.dormant_of(1).id, "ralts").id, E4)
        h.add_augment(0, "first_strike")
        h.act_as(0, skill(h, 0, snorlax, "slam"))                        # 跌倒：周围 1 格，按格 ID 先 F3 后 E4
        self.assertEqual([e["amount"] for e in h.events_of(0, "damage")][:2], [4, 3])   # 只有第一个命中 +1
        self.assertEqual((eevee.hp, ralts.hp), (3, 3))

    def test_counter_balance_restores_one_ep_after_the_first_normal_counter_of_each_round(self):
        h, pika, foe = table(red_tile=F3)
        other = h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, E4)   # 第二只会反击的敌人
        h.add_augment(1, "counter_balance")
        foe.ep = other.ep = 1
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual((foe.hp, foe.ep, pika.hp), (8, 1, 5))           # 反击花 1 EP，攻守转换再回 1
        self.assertEqual(h.events_of(1, "ep_restored"), [{"unit_id": foe.id, "amount": 1, "reason": "counter_balance"}])
        self.assertEqual(h.events_of(0, "augment_triggered"), [])
        h.act_as(0, attack(h, 0, pika, E4))
        self.assertEqual((other.hp, other.ep), (5, 0))                   # 本轮第二次反击不再恢复
        h.pass_round()                                                    # 下一轮：杰尼龟 1 + 恢复 1 = 2，反击 −1，攻守转换 +1
        h.set_actor(0)
        h.act(attack(h, 0, pika, F3))
        self.assertEqual(foe.ep, 2)

    def test_counter_balance_does_not_apply_to_intercepts(self):
        h, charm, squirt = table("charmander", red_tile=G4)
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, G3)
        h.add_augment(1, "counter_balance")
        squirt.ep = 1
        h.act_as(0, skill(h, 0, charm, "ember", target_tile=G3))
        self.assertEqual((squirt.ep, squirt.intercept_remainder), (0, 1))
        self.assertEqual(h.state.players[1].augment_state.get("counter_balance", 0), 0)


class TestBattleMomentum(unittest.TestCase):
    def _killer(self, red="squirtle"):
        h, pika, foe = duel("pikachu", red, E3, F3, red_hp=1)
        h.auto_choices = False
        h.set_ap(0, 10)
        h.set_ap(1, 10)
        h.add_augment(0, "battle_momentum")
        return h, pika, foe

    def test_the_killer_may_step_to_an_adjacent_tile_for_free_or_skip(self):
        h, pika, foe = self._killer()
        h.act_as(0, attack(h, 0, pika, F3))
        pending = h.state.pending_choice
        self.assertEqual((h.state.phase, pending.kind, pending.decider), (Phase.PENDING_CHOICE, "momentum_move", 0))
        self.assertEqual(pending.context, {"unit_id": pika.id, "options": [E2, D3, F3, E4]})
        self.assertEqual(h.view(0)["pending"], {"kind": "momentum_move", "context": pending.context})
        self.assertIsNone(h.view(1)["pending"])
        self.assertEqual((h.state.players[0].ap, pika.active_action_count), (8, 1))
        self.assertEqual(sorted(tuple(a.choice_ids) for a in h.legal(0)),
                         [("13",), ("21",), ("23",), ("31",), ("skip",)])
        self.assertEqual(h.legal(1), [])
        h.act(h.action(0, ActionKind.CHOOSE, route="momentum", choice_ids=["31"]))
        self.assertEqual((h.tile_of(pika.id), h.state.players[0].ap, pika.active_action_count),
                         (E4, 8, 1))                                     # 免费：不扣 AP、不计疲劳
        self.assertEqual((h.state.phase, h.state.active_player, h.state.pending_choice), (Phase.ACTION, 1, None))
        self.assertIn("战斗惯性", h.texts_of(0)[-1])
        h, pika, foe = self._killer()
        h.act_as(0, attack(h, 0, pika, F3))
        h.act(h.action(0, ActionKind.CHOOSE, route="momentum", choice_ids=["skip"]))
        self.assertEqual((h.tile_of(pika.id), h.state.phase), (E3, Phase.ACTION))

    def test_once_a_round_and_still_triggers_vigilance_and_fire(self):
        h, pika, foe = self._killer()
        h.act_as(0, attack(h, 0, pika, F3))
        h.act(h.action(0, ActionKind.CHOOSE, route="momentum", choice_ids=["skip"]))
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, F3, hp=1)
        h.act_as(0, attack(h, 0, pika, F3))                              # 本轮第二次击倒：不再给免费移动
        self.assertEqual((h.state.phase, h.state.pending_choice), (Phase.ACTION, None))
        h, pika, foe = self._killer()
        guard = h.set_active(h.morph(h.dormant_of(1).id, "snorlax").id, E5)   # E4 的另一个邻格是遗迹 E5
        h.act_as(1, h.action(1, ActionKind.GUARD, unit_id=guard.id))     # 对方在 E4 旁设了警戒
        h.act_as(0, attack(h, 0, pika, F3))
        h.act(h.action(0, ActionKind.CHOOSE, route="momentum", choice_ids=["31"]))
        self.assertEqual((h.tile_of(pika.id), pika.hp, guard.vigilance), (E4, 5, False))   # 警戒照常触发
        h, pika, foe = self._killer()
        environment.set_field(h.context(), E4, FieldKind.FIRE)
        h.act_as(0, attack(h, 0, pika, F3))
        h.act(h.action(0, ActionKind.CHOOSE, route="momentum", choice_ids=["31"]))
        self.assertEqual((h.tile_of(pika.id), pika.hp), (E4, 5))         # 踏进火焰照常受伤

    def test_kills_outside_the_action_phase_do_not_count(self):
        h, pika, foe = self._killer()
        h.set_round(3)                                                   # 下一轮是第 4 轮：没有强化选择
        status.apply(h.context(), foe, StatusKind.BURN)
        h.pass_round()                                                   # 轮末灼烧把它击倒
        self.assertEqual((foe.life.name, h.state.phase, h.state.pending_choice), ("DEFEATED", Phase.ACTION, None))
        h.pass_round()
        self.assertEqual((h.state.players[0].augment_state.get("battle_momentum", 0), h.state.round), (0, 5))


class TestImmediateEffects(unittest.TestCase):
    def _three_active(self, seed=3):
        """三只激活单位在 E3、D3、F3：初始伙伴 + 板凳席上的前两只。"""
        h = Harness(seed).arena()
        first = h.set_active(h.state.deploy.initial_unit_ids[0], E3)
        second, third = (h.set_active(h.dormant_of(0).id, tile) for tile in (D3, F3))
        return h, (first, second, third)

    def test_last_stand_heals_three_with_at_most_two_active_units_otherwise_one(self):
        h, (first, second, third) = self._three_active()
        third.hp = 1
        h.defeat(third.id)
        for unit in (first, second):
            unit.hp = 2
        h.add_augment(0, "last_stand")
        self.assertEqual([u.hp for u in (first, second)], [5, 5])
        h, (first, second, third) = self._three_active()
        for unit in (first, second, third):
            unit.hp = unit.max_hp - 1
        h.add_augment(0, "last_stand")
        self.assertEqual([u.hp for u in (first, second, third)], [u.max_hp for u in (first, second, third)])
        h, (first, second, third) = self._three_active()
        for unit in (first, second, third):
            unit.hp = 2
        h.add_augment(0, "last_stand")
        self.assertEqual([u.hp for u in (first, second, third)], [3, 3, 3])
        self.assertEqual([u.rp for u in (first, second, third)], [0, 0, 0])   # 回复不产生 RP

    def test_final_resonance_gives_one_rp_to_each_of_the_two_designated_units(self):
        h, (first, second, third) = self._three_active()
        h.add_augment(0, "final_resonance", [first.id, third.id])
        self.assertEqual(([u.rp for u in (first, second, third)], h.state.players[0].augment_targets["final_resonance"]),
                         ([1, 0, 1], [first.id, third.id]))
        self.assertEqual(own_view(h, first)["contributions"], ["growth"])
        self.assertEqual(h.state.players[0].rp_floor, 0)                # 私下选定：不计入公开下界

    def test_omniscience_extends_the_scout_range_to_two(self):
        h, pika, foe = table()
        h.set_content(G3, ContentKind.EMPTY)
        scout = h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=G3)
        self.assertEqual(h.preview_as(0, scout)["error_code"], "TARGET_OUT_OF_RANGE")
        h.add_augment(0, "omniscience")
        self.assertTrue(h.preview_as(0, scout)["accepted"])
        self.assertIn(scout.to_dict(), [a.to_dict() for a in h.legal(0)])


class TestEveryAugmentIsImplemented(unittest.TestCase):
    def test_each_augment_in_the_data_is_passive_or_has_an_on_choose_effect(self):
        """数据里的每一个强化都要有实现：登记了"选中即结算"的效果，或在被动生效的名单里（费用计算与钩子）。
        往数据里加强化而这个断言失败，说明还没有为它写实现。"""
        registry = DataRegistry.load()
        every = set(augment_id for tier in registry.ruleset.augment_tiers
                    for augment_id in registry.augment_ids_by_tier[tier])
        self.assertEqual((len(every), len(registry.augments)), (18, 18))
        self.assertEqual(every - augments.PASSIVE - set(augments.ON_CHOOSE), set())
        self.assertEqual(augments.PASSIVE & set(augments.ON_CHOOSE), set())      # 不重复归类


if __name__ == "__main__":
    unittest.main()
