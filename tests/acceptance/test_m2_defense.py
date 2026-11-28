"""M2 验收（防御与反应）：T18 护盾 / 守住 / 状态，T19 反击、拦截、警戒。"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.enums import ActionKind, FieldKind, StatusKind, UnitLife
from tests.helpers import duel

C3, D3, E3, F3, G3, H3, I3 = tuple(tile_id(x, 2) for x in range(2, 9))
E4, G4, H4 = tile_id(4, 3), tile_id(6, 3), tile_id(7, 3)
E5 = tile_id(4, 4)


def basic(h, player, unit, tile):
    return h.act(h.action(player, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile))


def skill(h, player, unit, skill_id, tile):
    return h.action(player, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile)


class TestT18ShieldAndProtect(unittest.TestCase):
    def test_T18_shield_absorbs_before_hp(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E5)
        h.set_actor(1)
        h.act(skill(h, 1, squirt, "withdraw", None))
        self.assertEqual((squirt.shield, squirt.ep, h.state.players[1].ap), (2, 2, 5))
        self.assertEqual(h.state.active_player, 0)

        h.act(skill(h, 0, pika, "thunder_shock", E5))

        self.assertEqual((squirt.hp, squirt.shield), (8, 0))           # 3 点伤害先扣 2 点护盾
        dealt = h.events_of(0, "damage")[0]
        self.assertEqual((dealt["damage"], dealt["absorbed"], dealt["amount"]), (3, 2, 1))
        self.assertTrue(squirt.has_status(StatusKind.ELECTRIFIED))     # 仍有正 HP 伤害，异常照常

    def test_T18_shield_fully_absorbed_blocks_status(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E5)
        squirt.shield = 3

        h.act(skill(h, 0, pika, "thunder_shock", E5))

        self.assertEqual((squirt.hp, squirt.shield), (9, 0))
        self.assertFalse(squirt.has_status(StatusKind.ELECTRIFIED))    # 没有 HP 损失，不附加异常

    def test_T18_small_hit_only_drains_shield(self):
        h, magikarp, squirt = duel("magikarp", "squirtle", E3, F3)
        h.set_actor(1)
        h.act(skill(h, 1, squirt, "withdraw", None))

        h.act(skill(h, 0, magikarp, "tackle", F3))

        self.assertEqual((squirt.hp, squirt.shield), (9, 1))           # 1 点伤害全被护盾吸收
        self.assertEqual(magikarp.hp, 4)                               # 杰尼龟近战反击：最低 1

    def test_T18_withdraw_rejected_at_shield_cap_and_shield_ends_with_round(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E5)
        squirt.shield = 3
        rejected = h.try_act(skill(h, 1, squirt, "withdraw", None))
        self.assertEqual((rejected.accepted, rejected.error_code), (False, "NOT_YOUR_TURN"))
        h.set_actor(1)
        rejected = h.try_act(skill(h, 1, squirt, "withdraw", None))
        self.assertEqual((rejected.accepted, rejected.error_code), (False, "NO_VALID_TARGET"))
        h.pass_round()
        self.assertEqual(squirt.shield, 0)                             # 护盾持续到本轮结束


class TestT19Counter(unittest.TestCase):
    def test_T19_adjacent_target_counters_once_without_recursion(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)

        basic(h, 0, pika, F3)

        self.assertEqual((squirt.hp, pika.hp), (8, 5))                 # 强袭 1；反击 1（威力 −1，最低 1）
        self.assertEqual((squirt.ep, squirt.reaction_used), (2, True))  # 反击花 1 EP 与本轮反应次数
        self.assertFalse(pika.reaction_used)                           # 反击不引发反击
        self.assertEqual(len(h.raw_events_of("counter_attacked")), 1)
        self.assertEqual(h.state.players[1].stats.counters, 1)

    def test_T19_no_counter_for_quick_attack_or_at_distance(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        h.act(skill(h, 0, pika, "quick_attack", F3))
        self.assertEqual((squirt.hp, pika.hp, squirt.ep, squirt.reaction_used), (8, 6, 3, False))

        h, pika, squirt = duel("pikachu", "squirtle", E3, H3)
        h.act(skill(h, 0, pika, "thunder_shock", H3))                  # 距离 3：打得到但反击不到
        self.assertEqual((squirt.hp, pika.hp, squirt.reaction_used), (6, 6, False))

    def test_T19_counter_uses_distance_after_push(self):
        # 推不动（身后是棋盘边缘）→ 仍相邻 → 反击（简化属性表里水对电中性：1 + 1 = 2）
        h, pika, squirt = duel("pikachu", "squirtle", I3, H3)
        h.learn(squirt.id, "water_pulse")                              # 进化技能：直接学会
        h.set_actor(1)
        h.act(skill(h, 1, squirt, "water_pulse", I3))
        self.assertEqual((pika.hp, pika.position, squirt.hp), (4, I3, 8))
        self.assertTrue(pika.reaction_used)

        # 推得开 → 不再相邻 → 没有反击；水之波动一路留下潮湿
        h, pika, squirt = duel("pikachu", "squirtle", G3, E3)
        h.learn(squirt.id, "water_pulse")
        h.set_actor(1)
        h.act(skill(h, 1, squirt, "water_pulse", G3))
        self.assertEqual((pika.hp, pika.position, squirt.hp), (4, H3, 9))
        self.assertFalse(pika.reaction_used)
        self.assertEqual([h.state.tiles[t].field for t in (F3, G3, H3)],
                         [FieldKind.WET, FieldKind.WET, FieldKind.NONE])

    def test_T19_sleeping_or_spent_target_does_not_counter(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        squirt.ep = 0
        basic(h, 0, pika, F3)
        self.assertEqual((squirt.hp, pika.hp), (8, 6))                 # 没有 EP：不能反击

        h, pika, snorlax = duel("pikachu", "snorlax", E3, F3)
        snorlax.hp = 9
        h.set_actor(1)
        h.act(skill(h, 1, snorlax, "rest", None))                       # 睡觉：回复 3，陷入睡眠
        self.assertEqual((snorlax.hp, snorlax.can_act()), (12, False))

        basic(h, 0, pika, F3)

        self.assertEqual((pika.hp, snorlax.hp), (6, 11))               # 受伤惊醒（强袭 2−护甲 1）；这次不反击
        self.assertFalse(snorlax.has_status(StatusKind.SLEEP))
        self.assertTrue(snorlax.can_act())
        self.assertEqual(snorlax.control_immunity_until, 2)            # 醒来后到下一轮结束免疫冰冻/睡眠


class TestT19Intercept(unittest.TestCase):
    def _formation(self, interceptor_species="squirtle", enabled=True):
        h, pika, magikarp = duel("pikachu", "magikarp", E3, G3)
        guard = h.set_active(h.morph(h.dormant_of(1).id, interceptor_species).id, G4, ep=3)
        h.state.intercept_enabled[1] = enabled
        return h, pika, magikarp, guard

    def test_T19_adjacent_armored_ally_takes_the_hit(self):
        h, pika, magikarp, squirt = self._formation()

        h.act(skill(h, 0, pika, "thunder_shock", G3))

        self.assertEqual((squirt.hp, magikarp.hp), (6, 5))             # 3 点全落在拦截者身上
        self.assertEqual((squirt.ep, squirt.reaction_used), (2, True))
        self.assertEqual(len(h.raw_events_of("intercepted")), 1)
        self.assertEqual(h.state.players[1].stats.intercepts, 1)

    def test_T19_no_intercept_when_disabled_or_arm_too_low(self):
        h, pika, magikarp, squirt = self._formation(enabled=False)
        h.act(skill(h, 0, pika, "thunder_shock", G3))
        self.assertEqual((squirt.hp, magikarp.hp), (9, 1))
        self.assertEqual(h.raw_events_of("intercepted"), [])

        h, pika, squirt, magikarp = self._formation(interceptor_species="magikarp")  # 换位：ARM 0 不能拦截
        h.act(skill(h, 0, pika, "thunder_shock", G3))
        self.assertEqual(h.raw_events_of("intercepted"), [])

    def test_T19_intercept_spends_the_shared_reaction(self):
        h, pika, magikarp, squirt = self._formation()
        h.act(skill(h, 0, pika, "thunder_shock", G3))
        ally = h.set_active(h.morph(h.dormant_of(0).id, "charmander").id, H4)   # 与拦截者相邻
        h.set_actor(0)

        basic(h, 0, ally, G4)

        self.assertEqual((squirt.hp, ally.hp, squirt.ep), (5, 7, 2))    # 反应次数已用于拦截：不再反击


class TestT19Vigilance(unittest.TestCase):
    def test_T19_first_enemy_entering_the_zone_is_struck(self):
        h, pika, squirt = duel("pikachu", "squirtle", C3, E5)
        h.set_actor(1)
        h.act(h.action(1, ActionKind.GUARD, unit_id=squirt.id))
        self.assertEqual((squirt.vigilance, h.state.players[1].ap, squirt.ep), (True, 5, 3))

        h.act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3, E3, E4]))

        self.assertEqual((pika.hp, pika.position), (5, E4))            # 进入 E4（四邻）时被警戒打到，移动继续
        self.assertEqual((squirt.vigilance, squirt.reaction_used, squirt.ep), (False, True, 2))
        self.assertEqual(len(h.raw_events_of("vigilance_triggered")), 1)

    def test_T19_vigilance_can_stop_the_mover_by_knockout(self):
        h, pika, squirt = duel("pikachu", "squirtle", C3, E5)
        pika.hp = 1
        h.set_actor(1)
        h.act(h.action(1, ActionKind.GUARD, unit_id=squirt.id))

        h.act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3, E3, E4]))

        self.assertEqual(pika.life, UnitLife.DEFEATED)                 # 余下的移动作废
        self.assertEqual(h.state.tiles[E4].occupant_id, None)
        self.assertEqual(h.state.players[1].stats.kills, 1)
        self.assertEqual((squirt.xp, squirt.rp), (1, 2))               # 击倒：+1 XP / +2 RP
