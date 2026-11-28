"""M2 验收（范围与异常）：T20 范围多目标与多陷阱，T21 状态刷新、免控、正确解除。"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.engine.context import RuleContext
from nexus.core.enums import ActionKind, ContentKind, StatusKind, UnitLife
from nexus.core.systems import status
from tests.helpers import duel

B3, C3, D3, E3, F3, G3 = tuple(tile_id(x, 2) for x in range(1, 7))
E4, H4 = tile_id(4, 3), tile_id(7, 3)
N, W = ContentKind.NONE, StatusKind.WEAKEN


def status_of(unit, kind):
    for instance in unit.statuses:
        if instance.kind == kind:
            return instance
    return None


def _kinds(h):
    """最近一次结算里伤害类事件的时间顺序（陷阱 → 它对施法者的伤害 → 击倒 → 余下命中）。"""
    return [e.kind for e in h.engine.last_events
            if e.kind.startswith(("trap_triggered", "damage", "unit_knocked_out"))]


def skill(h, player, unit, skill_id, tile=None):
    return h.act(h.action(player, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile))


def crowd(left_species, right_species):
    """卡比兽在 E3；它的左右 D3、F3 各站一个敌人；E4 是卡比己方的队友。"""
    h, snorlax, bystander = duel("snorlax", "magikarp", E3, H4)
    left = h.set_active(h.morph(h.dormant_of(1).id, left_species).id, D3, ep=3)
    right = h.set_active(h.morph(h.dormant_of(1).id, right_species).id, F3, ep=3)
    ally = h.set_active(h.morph(h.dormant_of(0).id, "charmander").id, E4)
    return h, snorlax, left, right, ally, bystander


class TestT20AreaOfEffect(unittest.TestCase):
    def test_T20_targets_resolved_in_tile_order_and_allies_untouched(self):
        h, snorlax, squirt, magikarp, ally, bystander = crowd("squirtle", "magikarp")

        skill(h, 0, snorlax, "slam")                         # 重压：周围 1，一般 +1，虚弱

        self.assertEqual((squirt.hp, magikarp.hp), (7, 2))   # 2+1−护甲1；2+1−护甲0
        self.assertEqual((ally.hp, bystander.hp), (7, 5))    # 友军免伤；范围外无关
        hits = [d["target"] for d in h.raw_events_of("damage")]
        self.assertEqual(hits[:2], [squirt.id, magikarp.id])  # 命中按格 ID 升序：D3 先于 F3
        self.assertIsNotNone(status_of(squirt, W))
        self.assertIsNotNone(status_of(magikarp, W))
        self.assertIsNone(status_of(ally, W))
        # 全部伤害结算完后，存活的相邻受击者按格序各反击一次
        self.assertEqual((snorlax.hp, squirt.ep, magikarp.ep), (10, 2, 2))
        self.assertEqual([d["target"] for d in h.raw_events_of("damage")][2:], [snorlax.id, snorlax.id])

    def test_T20_order_follows_tiles_not_unit_ids(self):
        h, snorlax, magikarp, squirt, ally, bystander = crowd("magikarp", "squirtle")

        skill(h, 0, snorlax, "slam")

        self.assertEqual([d["target"] for d in h.raw_events_of("damage")],
                         [magikarp.id, squirt.id, snorlax.id, snorlax.id])

    def test_T20_everything_resolves_even_if_caster_dies_to_a_trap(self):
        h, snorlax, bystander = duel("snorlax", "magikarp", E3, H4)
        snorlax.hp = 3
        h.set_content(D3, ContentKind.VOLTORB)
        h.set_content(F3, ContentKind.VOLTORB)
        target = h.set_active(h.morph(h.dormant_of(1).id, "magikarp").id, E4, ep=3)

        skill(h, 0, snorlax, "slam")

        self.assertEqual(snorlax.life, UnitLife.DEFEATED)            # 第一颗雷电球就把施法者炸倒
        self.assertEqual(target.hp, 2)                               # 余下命中仍结算：5 − 3
        self.assertEqual(_kinds(h), ["trap_triggered", "damage", "unit_knocked_out", "trap_triggered", "damage"])
        self.assertEqual(snorlax.hp, 0)                              # 第二颗雷电球没有让倒下的单位再扣血
        self.assertEqual(h.state.players[0].stats.traps_triggered, 2)   # 每颗各结算一次，不多不少
        self.assertEqual((h.state.tiles[D3].content_kind, h.state.tiles[F3].content_kind), (N, N))
        self.assertFalse(target.reaction_used)                       # 施法者已倒：没有反击
        self.assertEqual((h.state.players[1].stats.kills, target.xp, target.rp), (1, 0, 0))   # 环境击倒无单位奖励

    def test_T20_hits_before_the_trap_still_resolve(self):
        h, snorlax, bystander = duel("snorlax", "magikarp", E3, H4)
        snorlax.hp = 3
        target = h.set_active(h.morph(h.dormant_of(1).id, "magikarp").id, D3, ep=3)
        h.set_content(F3, ContentKind.VOLTORB)

        skill(h, 0, snorlax, "slam")

        self.assertEqual((target.hp, snorlax.life), (2, UnitLife.DEFEATED))
        self.assertEqual(_kinds(h), ["damage", "trap_triggered", "damage", "unit_knocked_out"])


class TestT21StatusRefresh(unittest.TestCase):
    def test_T21_same_status_refreshes_duration_without_stacking(self):
        h, charmander, squirt = duel("charmander", "squirtle", E3, G3)

        skill(h, 0, charmander, "ember", G3)                # 火花：1 + 1 − 护甲 1 − 水抵抗火 1 = 1；灼烧
        self.assertEqual((squirt.hp, status_of(squirt, StatusKind.BURN).remaining), (8, 2))
        h.pass_round()                                      # 第 1 轮末：灼烧固定 1 点
        self.assertEqual((squirt.hp, status_of(squirt, StatusKind.BURN).remaining), (7, 1))

        h.set_actor(0)
        skill(h, 0, charmander, "ember", G3)                # 再次灼烧：只刷新时长
        self.assertEqual(squirt.hp, 6)
        self.assertEqual(len([s for s in squirt.statuses if s.kind == StatusKind.BURN]), 1)
        self.assertEqual(status_of(squirt, StatusKind.BURN).remaining, 2)

        h.pass_round()
        self.assertEqual((squirt.hp, status_of(squirt, StatusKind.BURN).remaining), (5, 1))
        h.pass_round()
        self.assertEqual((squirt.hp, status_of(squirt, StatusKind.BURN)), (4, None))   # 两次轮末后解除
        h.pass_round()
        self.assertEqual(squirt.hp, 4)                      # 解除后不再掉血

    def test_T21_weaken_reduces_next_damage_once_then_is_consumed(self):
        h, snorlax, squirt, magikarp, ally, bystander = crowd("squirtle", "magikarp")
        pika = h.set_active(h.morph(h.dormant_of(0).id, "pikachu").id, B3, ep=3)
        skill(h, 0, snorlax, "slam")
        self.assertEqual(pika.hp, 6)                        # 范围之外

        skill(h, 1, squirt, "water_gun", B3)                # 虚弱中的水枪：1 + 1 − 0 − 1 = 1

        self.assertEqual(pika.hp, 5)
        self.assertIsNone(status_of(squirt, W))             # 触发后解除
        self.assertEqual(pika.reaction_used, False)         # 距离 2：无反击

    def test_T21_leech_drains_at_round_end_and_heals_its_source(self):
        h, bulba, squirt = duel("bulbasaur", "squirtle", E3, G3)
        bulba.hp = 6

        skill(h, 0, bulba, "leech_seed", G3)                # 寄生种子：不造成伤害，所以没有反击

        self.assertEqual((squirt.hp, squirt.reaction_used, squirt.ep), (9, False, 3))
        h.pass_round()
        self.assertEqual((squirt.hp, bulba.hp), (8, 7))     # 轮末：被寄生者 −1，施加者 +1


class TestT21ControlImmunity(unittest.TestCase):
    def test_T21_freeze_and_sleep_grant_immunity_until_end_of_next_round(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        state = h.state
        ctx = RuleContext(state, h.registry, 0, state.action_id, "TEST")
        state.round = 5

        self.assertTrue(status.apply(ctx, pika, StatusKind.FREEZE))
        self.assertEqual((pika.can_act(), pika.can_move()), (True, False))   # 冰冻只禁移动
        status.round_end_expire(ctx)                        # 冰冻持续 1 次轮末：第 5 轮末解除
        self.assertEqual((pika.can_move(), pika.control_immunity_until), (True, 6))
        for round_no in (5, 6):
            state.round = round_no
            self.assertFalse(status.apply(ctx, pika, StatusKind.SLEEP))
            self.assertFalse(status.apply(ctx, pika, StatusKind.FREEZE))

        state.round = 7                                     # 下一轮结束之后才恢复可能
        self.assertTrue(status.apply(ctx, pika, StatusKind.SLEEP))
        self.assertFalse(pika.can_act())                    # 睡眠：不能主动行动或反击
        self.assertTrue(status.apply(ctx, pika, StatusKind.BURN))    # 免控只针对冰冻与睡眠
        status.round_end_expire(ctx)
        self.assertTrue(pika.can_act())                     # 睡眠持续 1 次轮末后正确解除
        self.assertIsNone(status_of(pika, StatusKind.SLEEP))
