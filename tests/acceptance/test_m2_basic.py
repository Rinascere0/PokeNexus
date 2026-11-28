"""M2 验收（基础）：T12 强袭雷电球、T13 强袭各类内容、T14 电击杰尼龟、T15 休眠受击、
T16 免疫与双属性、T17 最低 1 与守住。

期望值都按规则书 §8 的面板手算，不从代码反推。坐标约定同 M1：第 3 行全是平地。
"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.enums import ActionKind, ContentKind, ElementType, StatusKind, UnitLife
from tests.helpers import Harness, duel

C3, D3, E3, F3, G3, H3 = (tile_id(2, 2), tile_id(3, 2), tile_id(4, 2), tile_id(5, 2), tile_id(6, 2), tile_id(7, 2))
E4, H4 = tile_id(4, 3), tile_id(7, 3)
E5 = tile_id(4, 4)                       # 遗迹格，任何单位都能停留
REGISTRY = DataRegistry.load()


def basic(h, unit, tile):
    return h.act(h.action(0, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile))


def skill(h, unit, skill_id, tile):
    return h.act(h.action(0, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile))


class TestT12Voltorb(unittest.TestCase):
    def test_T12_attacker_takes_3_trap_removed_opponent_sees_only_hp_loss(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E4)      # 杰尼龟相邻：看得见攻击者
        h.set_content(F3, ContentKind.VOLTORB)
        self.assertEqual((pika.hp, h.state.players[0].ap), (6, 6))

        basic(h, pika, F3)

        self.assertEqual((pika.hp, pika.damage_action_count, h.state.players[0].ap), (3, 1, 4))
        self.assertEqual(h.state.tiles[F3].content_kind, ContentKind.NONE)   # 陷阱移除
        self.assertTrue(h.state.tiles[F3].cleared)
        # 攻击者得到精确来源
        self.assertEqual([d["trap"] for d in h.events_of(0, "trap_triggered")], ["voltorb"])
        self.assertTrue(any("雷电球" in text for text in h.texts_of(0)))
        # 对方看得见攻击者：看到它掉了 3 点 HP，但日志里没有陷阱身份
        self.assertEqual(h.events_of(1, "trap_triggered"), [])
        self.assertFalse(any("雷电球" in text for text in h.texts_of(1)))
        self.assertEqual(h.events_of(1, "damage"), [{"target": pika.id, "amount": 3}])
        self.assertEqual(h.events_of(1, "tile_cleared"), [{"tile": F3, "cleared": True}])   # 清理状态本身公开
        self.assertEqual(squirt.hp, 9)                             # 相邻的敌人不受爆炸影响


class TestT13BasicAttackContents(unittest.TestCase):
    """强袭己方休眠 / 空格 / 资源 / 裂隙：无伤 / 清理 / 破坏 / 保留，费用一律 2 AP。"""

    def _setup(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        return h, pika

    def test_T13_own_dormant_partner_is_unharmed_and_not_activated(self):
        h, pika = self._setup()
        partner = h.set_dormant(h.dormant_of(0).id, F3)
        partner.located = False                                    # 拥有者还不知道伙伴在这里
        full = partner.hp

        basic(h, pika, F3)

        self.assertEqual((partner.life, partner.hp), (UnitLife.DORMANT, full))
        self.assertTrue(partner.located)                           # 但现在知道了
        self.assertEqual(h.state.tiles[F3].content_kind, ContentKind.DORMANT_UNIT)
        self.assertEqual(h.state.players[0].ap, 4)
        self.assertIn(partner.id, [a for a in h.view(0)["tiles"][F3].values()])

    def test_T13_empty_dark_tile_is_cleared(self):
        h, pika = self._setup()
        h.set_content(F3, ContentKind.EMPTY)

        basic(h, pika, F3)

        self.assertEqual((h.state.tiles[F3].content_kind, h.state.tiles[F3].cleared), (ContentKind.NONE, True))
        self.assertEqual(h.state.players[0].ap, 4)

    def test_T13_item_and_fragment_are_destroyed(self):
        for kind in ("item", "fragment"):
            h, pika = self._setup()
            if kind == "item":
                h.set_item(F3, "potion")
            else:
                h.set_content(F3, ContentKind.FRAGMENT)

            basic(h, pika, F3)

            self.assertEqual(h.state.tiles[F3].content_kind, ContentKind.NONE, kind)
            self.assertTrue(h.state.tiles[F3].cleared, kind)
            self.assertNotIn(F3, h.state.map_items, kind)
            self.assertEqual(h.state.players[0].ap, 4, kind)
            self.assertTrue(any("破坏" in text for text in h.texts_of(0)), kind)

    def test_T13_rift_survives_and_attacker_learns_it(self):
        h, pika = self._setup()
        h.set_content(F3, ContentKind.RIFT)

        basic(h, pika, F3)

        self.assertEqual(h.state.tiles[F3].content_kind, ContentKind.RIFT)
        self.assertFalse(h.state.tiles[F3].cleared)
        self.assertEqual(h.state.players[0].ap, 4)
        self.assertEqual(h.view(0)["tiles"][F3]["intel"]["kind"], "rift")
        self.assertEqual(h.view(1)["tiles"][F3]["intel"], None)     # 对方什么也没学到


class TestT14ThunderShock(unittest.TestCase):
    def test_T14_deals_3_and_no_counter_at_distance_2(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E5)
        preview = h.engine.preview(0, h.action(0, ActionKind.SKILL, unit_id=pika.id,
                                               skill_id="thunder_shock", target_tile=E5))
        self.assertEqual((preview["accepted"], preview["ap"], preview["ep"]), (True, 2, 1))

        skill(h, pika, "thunder_shock", E5)

        self.assertEqual(squirt.hp, 6)                 # ATK 2 + 威力 1 − 护甲 1 + 克制 1 = 3
        self.assertEqual((pika.hp, squirt.ep, squirt.reaction_used), (6, 3, False))   # 距离 2：无反击
        self.assertEqual((pika.ep, pika.damage_action_count, h.state.players[0].ap), (2, 1, 4))
        self.assertTrue(squirt.has_status(StatusKind.ELECTRIFIED))     # 感电：造成正 HP 伤害才附加

    def test_T15_dormant_target_takes_neutral_damage_wakes_and_cannot_counter(self):
        h = Harness(3).arena()
        pika = h.set_active(h.morph(h.dormant_of(0).id, "pikachu").id, E3, ep=3)
        squirt = h.set_dormant(h.morph(h.dormant_of(1).id, "squirtle").id, E5)
        h.take_turn(0)

        skill(h, pika, "thunder_shock", E5)

        # 休眠单位忽略属性表但保留护甲：2 + 1 − 1 = 2（规则书 §10 的例子）
        self.assertEqual(squirt.hp, 7)
        self.assertEqual(squirt.life, UnitLife.ACTIVE)                 # 存活后自动激活
        self.assertEqual((squirt.ep, squirt.reaction_used, pika.hp), (2, False, 6))   # EP=2，本次无反击
        self.assertEqual(h.state.tiles[E5].occupant_id, squirt.id)
        self.assertEqual(h.state.tiles[E5].content_kind, ContentKind.NONE)


class TestT16ImmuneAndDual(unittest.TestCase):
    def test_T16_ground_is_immune_to_electric(self):
        h, pika, onix = duel("pikachu", "onix", E3, E5)

        skill(h, pika, "thunder_shock", E5)

        self.assertEqual(onix.hp, 10)                                  # 地面免疫电：整次伤害 0（不是最低 1）
        self.assertFalse(onix.has_status(StatusKind.ELECTRIFIED))      # 没有正 HP 伤害，不附加异常

    def test_T16_dual_type_modifiers_add_up(self):
        chart = REGISTRY.type_chart
        self.assertEqual(chart.modifier(ElementType.ELECTRIC, [ElementType.WATER, ElementType.FLYING]), 2)
        self.assertEqual(chart.modifier(ElementType.WATER, [ElementType.WATER, ElementType.GRASS]), -2)
        self.assertEqual(chart.modifier(ElementType.GRASS, [ElementType.GHOST, ElementType.POISON]), -1)
        self.assertEqual(chart.modifier(ElementType.PSYCHIC, [ElementType.FIGHTING, ElementType.POISON]), 2)
        self.assertEqual(chart.modifier(ElementType.ELECTRIC, [ElementType.WATER, ElementType.GROUND]), 0)
        self.assertTrue(chart.is_immune(ElementType.FIGHTING, [ElementType.GHOST]))
        self.assertFalse(chart.is_immune(ElementType.FIGHTING, [ElementType.POISON]))

    def test_T16_dual_type_damage_in_battle(self):
        h, squirt, bulba = duel("squirtle", "bulbasaur", E3, E5)
        skill(h, squirt, "water_gun", E5)
        self.assertEqual(bulba.hp, 7)                 # 1 + 1 − 1 − 1（草抵抗水）→ 最低 1

        h, pika, gyara = duel("pikachu", "gyarados", E3, E5)
        skill(h, pika, "thunder_shock", E5)
        self.assertEqual(gyara.hp, 2)                 # 2 + 1 − 0 + 2（水、飞行各 +1）

        h, pidgey, bulba = duel("pidgey", "bulbasaur", E3, E5)
        skill(h, pidgey, "gust", E5)
        self.assertEqual(bulba.hp, 6)                 # 1 + 1 − 1 + 1（飞行克草；毒中性）= 2


class TestT17MinimumOneAndProtect(unittest.TestCase):
    def test_T17_direct_damage_never_below_1(self):
        h, pika, onix = duel("pikachu", "onix", E3, F3)

        basic(h, pika, F3)

        # 强袭：ATK 2 + 0 − 护甲 2 − 岩石抵抗一般 1 = −1 → 最低 1
        self.assertEqual(onix.hp, 9)
        # 大岩蛇反击（相邻）：ATK 1 + 威力 −1 − 护甲 0 = 0 → 同样最低 1
        self.assertEqual(pika.hp, 5)
        self.assertEqual((onix.ep, onix.reaction_used), (2, True))

    def test_T17_protect_reduces_damage_to_zero(self):
        h, pika, riolu = duel("pikachu", "riolu", E3, E5)
        h.set_actor(1)
        h.act(h.action(1, ActionKind.SKILL, unit_id=riolu.id, skill_id="detect"))
        self.assertTrue(riolu.has_status(StatusKind.PROTECT))
        self.assertEqual((h.state.players[1].ap, riolu.ep), (5, 2))
        self.assertEqual(h.state.active_player, 0)

        skill(h, pika, "thunder_shock", E5)

        self.assertEqual(riolu.hp, 7)                                 # 守住：例外地是 0
        self.assertFalse(riolu.has_status(StatusKind.PROTECT))        # 守住被消耗
        self.assertFalse(riolu.has_status(StatusKind.ELECTRIFIED))    # 附带异常一并挡下
        self.assertEqual(pika.ep, 2)                                  # 技能照常付费
