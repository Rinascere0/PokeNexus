"""M3 验收（成长来源）：治疗 / 拦截的支援余量、对手 RP 的公开下界、资源 XP 的去重与每轮一次。"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.enums import ContentKind, UnitLife
from tests.helpers import duel

E3, D3, E4, F3, G3, G4 = (tile_id(x, y) for x, y in ((4, 2), (3, 2), (4, 3), (5, 2), (6, 2), (6, 3)))
FAR = tile_id(8, 6)


def skill(h, unit, skill_id, **kwargs):
    return h.action(0, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, **kwargs)


class TestSupportRemainder(unittest.TestCase):
    def test_healing_an_ally_three_hp_gives_one_support_rp_once_per_round(self):
        h, ralts, foe = duel("ralts", "squirtle", E3, FAR)
        ally = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, G3)     # 距离 2，在治愈波动的射程内
        h.set_ap(0, 6)
        cast = skill(h, ralts, "heal_pulse", target_tile=G3)
        ally.hp = 4
        h.act_as(0, cast)
        self.assertEqual((ally.hp, ralts.rp, ralts.heal_remainder, ralts.heal_rp_this_round), (7, 1, 0, True))
        self.assertIn("support", next(u for u in h.view(0)["own_units"] if u["id"] == ralts.id)["contributions"])
        self.assertEqual((h.state.players[0].ap, ralts.ep), (4, 2))
        self.assertEqual(h.state.players[0].rp_floor, 0)                   # 支援所得是私密的
        ally.hp = 4
        h.act_as(0, cast)
        self.assertEqual((ally.hp, ralts.rp, ralts.heal_remainder), (7, 1, 0))   # 满 3 但本轮已拿过：阈值丢弃
        h.pass_round()                                                      # 轮始清"每轮一次"，余量跨轮保留
        self.assertEqual((ralts.heal_rp_this_round, ralts.ep), (False, 2))
        ally.hp = 6
        h.act_as(0, cast)
        self.assertEqual((ralts.heal_remainder, ralts.rp), (1, 1))         # 只算实际回复量：余 1
        ally.hp = 5
        h.act_as(0, cast)
        self.assertEqual((ally.hp, ralts.heal_remainder, ralts.rp), (7, 0, 2))

    def test_self_healing_and_card_healing_do_not_count(self):
        h, ivy, foe = duel("ivysaur", "squirtle", E3, FAR)
        ally = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, G3)
        h.set_ap(0, 6)
        ivy.hp = 4
        h.act_as(0, skill(h, ivy, "synthesis"))                            # 光合作用：回复自己 4
        self.assertEqual((ivy.hp, ivy.rp, ivy.heal_remainder), (8, 0, 0))
        ally.hp = 2
        potion = h.give_card(0, "potion")
        h.act_as(0, h.action(0, ActionKind.PLAY_CARD, unit_id=ally.id, card_instance_id=potion))
        self.assertEqual((ally.hp, ally.rp, ally.heal_remainder), (5, 0, 0))   # 道具的回复不归任何单位


class TestInterceptRemainder(unittest.TestCase):
    def test_intercepted_hp_loss_accumulates_across_rounds_into_one_support_rp(self):
        h, riolu, squirt = duel("riolu", "squirtle", E3, G4)               # 波导弹：ATK 2 + 威力 1 − 护甲 1 = 2
        target = h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, G3)
        shot = skill(h, riolu, "aura_sphere", target_tile=G3)
        h.act_as(0, shot)                                                   # 打到 G3，被 G4 的杰尼龟拦截
        self.assertEqual((target.hp, squirt.hp, squirt.intercept_remainder, squirt.rp), (7, 7, 2, 0))
        self.assertEqual((h.state.players[1].stats.intercepts, squirt.ep, squirt.reaction_used), (1, 2, True))
        h.pass_round()                                                      # 拦截每轮一次；余量跨轮保留
        self.assertEqual(squirt.ep, 3)
        h.act_as(0, shot)
        self.assertEqual((squirt.hp, squirt.intercept_remainder, squirt.rp), (5, 1, 1))   # 2 + 2：满 3 给 1 RP，余 1
        self.assertIn("support", next(u for u in h.view(1)["own_units"] if u["id"] == squirt.id)["contributions"])

    def test_only_real_hp_loss_counts_not_what_the_shield_absorbed(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, G4)              # 电击克制水：ATK 2 + 威力 1 − 护甲 1 + 1 = 3
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, G3)
        squirt.shield = 2
        h.act_as(0, skill(h, pika, "thunder_shock", target_tile=G3))
        self.assertEqual((squirt.hp, squirt.shield, squirt.intercept_remainder, squirt.rp), (8, 0, 1, 0))   # 只算 1


class TestRpFloor(unittest.TestCase):
    def prepare_evolution(self, h, unit):
        unit.xp = 2
        h.give_fragments(0, 2)

    def test_knockout_is_public_to_the_victim_and_relic_claims_to_everyone(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, F3, red_hp=1)
        h.set_ap(0, 6)
        h.act_as(0, h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=F3))
        self.assertEqual((pika.xp, pika.rp, h.state.players[0].rp_floor), (1, 2, 2))   # 击倒：+1 XP / +2 RP
        self.assertEqual(h.view(1)["opponent"]["rp_floor"], 2)
        self.prepare_evolution(h, pika)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        self.assertEqual((pika.rp, h.state.players[0].rp_floor), (3, 3))   # 对方已知它的身份：进化的 +1 RP 也算公开

    def test_evolution_the_opponent_cannot_see_stays_private(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, FAR)
        h.set_ap(0, 6)
        self.prepare_evolution(h, pika)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        self.assertEqual((pika.rp, h.state.players[0].rp_floor), (1, 0))
        self.assertEqual((h.events_of(1, "evolved"), h.view(1)["opponent"]["augment_count"]), ([], 0))

    def test_visible_evolution_is_reported_to_the_opponent(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, G3)                 # 距离 2：看得见，相邻才知道身份
        h.set_ap(0, 6)
        h.refresh_vision()
        self.prepare_evolution(h, pika)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        shown = h.events_of(1, "evolved")
        self.assertEqual(len(shown), 1)
        self.assertEqual(set(shown[0]), {"unit_id"})                       # 看得见它在变化，但不知道它是谁
        self.assertFalse(any("雷丘" in text for text in h.texts_of(1)))
        h, pika, foe = duel("pikachu", "squirtle", E3, F3)                 # 相邻：身份已知
        h.set_ap(0, 6)
        h.refresh_vision()
        self.prepare_evolution(h, pika)
        h.act_as(0, h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu"))
        self.assertTrue(any("皮卡丘" in text and "进化成了 雷丘" in text for text in h.texts_of(1)))
        self.assertIn("皮卡丘（E3） 进化成了 雷丘，学会「十万伏特」", h.texts_of(0))   # 自己人看到进化前后与位置
        known = next(e for e in h.view(1)["enemy_units"] if e["unit_id"] == pika.id)
        self.assertEqual((known["species_id"], known["stats"]["max_hp"], known["stats"]["atk"]), ("raichu", 8, 3))


class TestResourceXp(unittest.TestCase):
    def test_resource_xp_is_deduped_per_tile_and_limited_to_once_per_unit_per_round(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, FAR)
        h.set_ap(0, 6)
        h.set_content(F3, ContentKind.FRAGMENT)
        h.set_item(D3, "energy_drink")
        h.set_content(E4, ContentKind.FRAGMENT)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual((pika.xp, h.state.players[0].fragments, h.state.players[0].stats.fragments_found), (1, 1, 1))
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=D3))
        self.assertEqual((pika.xp, pika.resource_xp_this_round), (1, True))   # 同一只单位每轮只拿一次
        self.assertEqual(h.view(0)["you"]["hand"][-1]["id"], "energy_drink")   # 地图道具进入手牌
        self.assertEqual(h.state.players[0].stats.items_found, 1)
        self.assertEqual(sorted(h.state.players[0].xp_keys), ["tile:%d" % D3, "tile:%d" % F3])
        h.pass_round()
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E4))
        self.assertEqual((pika.xp, h.state.players[0].fragments), (2, 2))   # 下一轮又能拿一次
        self.assertEqual((h.state.players[0].stats.explores, len(h.view(0)["you"]["hand"])), (3, 6))

    def test_knockout_rewards_are_not_given_twice_or_to_a_dead_killer(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, F3, red_hp=1)
        h.set_ap(0, 6)
        h.act_as(0, h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=F3))
        self.assertEqual(foe.life, UnitLife.DEFEATED)
        self.assertIn("ko:%d" % foe.id, h.state.players[0].xp_keys)          # 去重键：同一个击倒只发一次
        self.assertEqual((h.state.players[0].stats.kills, h.state.players[1].stats.kills), (1, 0))
        h.defeat(pika.id)                                                    # 环境击倒：计对方击杀数，没有任何单位奖励
        self.assertEqual((h.state.players[1].stats.kills, h.state.players[1].rp_floor, h.state.players[0].rp_floor),
                         (1, 0, 2))


if __name__ == "__main__":
    unittest.main()
