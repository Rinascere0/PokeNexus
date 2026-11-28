"""M3 验收（融合）：T27 距离与次数；另含 LINK 的条件与 6 种链接各自的触发。

标签按单位**当时**的属性 / 定位判定：导电网络 = 电 + 水，火翼 = 火 + 飞行，绿洲 = 草 + 水，
攻守相济 = 攻击定位 + 防御定位，精神网络 = 支援定位 + 任意，共同成长 = 任意两只。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.enums import ContentKind, FieldKind, Weather
from nexus.core.model_game import FusionLink
from nexus.core.systems import environment
from tests.helpers import duel

B8, D2, E3, E7, E8, D3, F3, G2, G3, G4 = (tile_id(1, 7), tile_id(3, 1), tile_id(4, 2), tile_id(4, 6), tile_id(4, 7),
                                         tile_id(3, 2), tile_id(5, 2), tile_id(6, 1), tile_id(6, 2), tile_id(6, 3))
FAR = tile_id(8, 6)


def link(h, first, second, route, player=0):
    return h.action(player, ActionKind.LINK, unit_id=first.id, target_unit=second.id, route=route)


def attack(h, player, unit, tile):
    return h.action(player, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile)


def skill(h, player, unit, skill_id, **kwargs):
    return h.action(player, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, **kwargs)


def ready(h, ap=10, round_no=5):
    """第 5 轮（链接开放的第一轮），双方 AP 给足，轮到蓝方。"""
    h.set_round(round_no)
    h.set_ap(0, ap)
    h.set_ap(1, ap)
    return h


def team_link(blue, red="eevee", red_tile=FAR, partner="eevee", partner_tile=D3, route="grow_together",
              seed=3, ap=10):
    """新开一局：蓝方 blue 站 E3，再从板凳席拉一只 partner 站 partner_tile，两者建立 route 链接。
    返回 (harness, blue, partner, 敌人)。"""
    h, unit, foe = duel(blue, red, E3, red_tile, seed=seed)
    ready(h, ap=ap)
    mate = h.set_active(h.morph(h.dormant_of(0).id, partner).id, partner_tile)
    h.act_as(0, link(h, unit, mate, route))
    return h, unit, mate, foe


class TestT27Link(unittest.TestCase):
    def test_link_needs_round_five_two_different_active_units_within_four_and_matching_tags(self):
        h, pika, foe = duel("pikachu", "eevee", E3, FAR)
        squirt = h.set_active(h.morph(h.dormant_of(0).id, "squirtle").id, D3)
        pidgey = h.set_active(h.morph(h.dormant_of(0).id, "pidgey").id, F3)
        ready(h, round_no=4)
        command = link(h, pika, squirt, "conductive_network")
        self.assertEqual(h.preview_as(0, command)["error_code"], "WRONG_ROUND")
        h.set_round(5)
        for bad in (link(h, pika, pika, "grow_together"), link(h, pika, foe, "grow_together"),
                    link(h, pika, h.dormant_of(0), "grow_together")):
            self.assertEqual(h.preview_as(0, bad)["error_code"], "ILLEGAL_TARGET")
        self.assertEqual(h.preview_as(0, link(h, pika, squirt, "fire_wing"))["error_code"], "LINK_REQUIREMENTS")
        self.assertEqual(h.preview_as(0, link(h, pika, squirt, "nonsense"))["error_code"], "ILLEGAL_TARGET")
        offered = sorted((a.route, a.unit_id, a.target_unit) for a in h.legal_of(0, ActionKind.LINK))
        self.assertEqual(offered, sorted([                                 # 三对单位各能组成一个"共同成长"；电 + 水另有导电网络
            ("grow_together", pika.id, squirt.id), ("grow_together", pika.id, pidgey.id),
            ("grow_together", squirt.id, pidgey.id), ("conductive_network", pika.id, squirt.id)]))
        preview = h.preview_as(0, command)
        self.assertEqual((preview["ap"], preview["fatigue_ap"]), (2, 0))
        h.act_as(0, command)
        low, high = sorted((pika.id, squirt.id))
        self.assertEqual(h.state.players[0].fusion,
                         FusionLink(link_id="conductive_network", unit_a=low, unit_b=high, round_established=5))
        self.assertEqual((h.state.players[0].link_used, h.state.players[0].ap, pika.active_action_count,
                          squirt.active_action_count), (True, 8, 0, 0))         # 玩家行动：不计疲劳
        made = h.events_of(0, "link_established")[0]
        self.assertEqual((made["link_id"], made["name"], made["unit_a"], made["unit_b"]),
                         ("conductive_network", "导电网络", low, high))
        self.assertIn("建立了融合链接「导电网络」", h.texts_of(0)[1])
        self.assertEqual(h.events_of(1, "link_established"), [{"player": 0}])   # 对手只知道"建立了"
        self.assertEqual((h.view(1)["opponent"]["link_established"], h.view(1)["opponent"]["link_id"]), (True, None))
        self.assertEqual(h.view(0)["you"]["fusion"], {"link_id": "conductive_network", "name": "导电网络",
                                                      "unit_a": low, "unit_b": high})
        self.assertEqual(h.preview_as(0, link(h, pika, pidgey, "grow_together"))["error_code"], "ALREADY_USED")
        h.defeat(squirt.id)                                                  # 成员死亡：链接失效，且不可再建
        self.assertEqual((h.state.players[0].fusion, h.state.players[0].link_used), (None, True))
        self.assertEqual(h.preview_as(0, link(h, pika, pidgey, "grow_together"))["error_code"], "ALREADY_USED")

    def test_distance_five_is_too_far_to_establish(self):
        h, pika, foe = duel("pikachu", "eevee", E3, FAR)
        ready(h)
        squirt = h.set_active(h.morph(h.dormant_of(0).id, "squirtle").id, E8)   # 与 E3 相距 5
        self.assertEqual(h.preview_as(0, link(h, pika, squirt, "conductive_network"))["error_code"],
                         "TARGET_OUT_OF_RANGE")
        h.set_active(squirt.id, E7)                                          # 相距 4
        self.assertTrue(h.preview_as(0, link(h, pika, squirt, "conductive_network"))["accepted"])

    def test_a_link_triggers_at_distance_four_but_not_five_and_only_once_a_round(self):
        h, pika, eevee, foe = team_link("pikachu", red="squirtle", red_tile=F3, partner="eevee")
        foe.hp = 1
        h.set_active(eevee.id, E8)                                           # 相距 5：不触发，也不占用本轮的触发
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual((foe.life.name, pika.xp, eevee.xp), ("DEFEATED", 1, 0))
        self.assertEqual(h.state.players[0].fusion.last_triggered_round, 0)
        self.assertNotIn("link_triggered", h.kinds_of(0))
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, F3, hp=1)
        h.set_active(eevee.id, E7)                                           # 相距 4：触发一次
        h.act_as(0, attack(h, 0, pika, F3))
        self.assertEqual((pika.xp, eevee.xp, h.state.players[0].fusion.last_triggered_round), (2, 1, 5))
        self.assertEqual([e["source"] for e in h.events_of(0, "xp_gained")], ["ko", "link"])
        self.assertEqual((eevee.rp, eevee.contributions), (0, 0))            # 只给 XP：没有 RP，也没有贡献
        h.set_content(D3, ContentKind.FRAGMENT)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=D3))   # 本轮已触发过
        self.assertEqual((pika.xp, eevee.xp, h.state.players[0].fusion.last_triggered_round), (3, 1, 5))
        h.pass_round()                                                       # 下一轮重新可用
        h.set_active(h.morph(h.dormant_of(1).id, "pikachu").id, F3, hp=1)
        h.set_actor(0)
        h.act(attack(h, 0, pika, F3))
        self.assertEqual((pika.xp, eevee.xp, h.state.players[0].fusion.last_triggered_round), (4, 2, 6))
        self.assertEqual([e["amount"] for e in h.events_of(0, "xp_gained")], [1, 1])   # 各 +1：额外 XP 不再触发自身


class TestConductiveNetwork(unittest.TestCase):
    def test_replaces_normal_conduction_and_recovers_one_ep_for_the_electric_side(self):
        h, pika, squirt, foe = team_link("pikachu", partner="squirtle", route="conductive_network")
        ralts = h.set_active(h.morph(h.dormant_of(1).id, "ralts").id, G3)
        h.set_active(foe.id, F3)
        environment.set_field(h.context(), F3, FieldKind.WET)
        environment.set_field(h.context(), G3, FieldKind.WET)
        h.act_as(0, skill(h, 0, pika, "thunder_shock", target_tile=G3))
        self.assertEqual((foe.hp, ralts.hp), (4, 5))                        # 电击 3；传导 1 固定伤害
        self.assertEqual(pika.ep, 3)                                        # 3 − 1（技能）+ 1（链接）
        self.assertEqual([e["amount"] for e in h.events_of(0, "damage")][:2], [3, 1])
        triggered = h.events_of(0, "link_triggered")[0]
        self.assertEqual((triggered["link_id"], triggered["name"], triggered["unit_a"], triggered["unit_b"]),
                         ("conductive_network", "导电网络", min(pika.id, squirt.id), max(pika.id, squirt.id)))
        self.assertEqual(h.events_of(1, "link_triggered"), [triggered])     # 首次触发后对手得知类型
        self.assertIn("对方的融合链接「导电网络」发动", h.texts_of(1))
        self.assertEqual(h.view(1)["opponent"]["link_id"], "conductive_network")
        h.act_as(0, skill(h, 0, pika, "thunder_shock", target_tile=G3))     # 本轮已触发：普通传导照旧，但没有 EP
        self.assertEqual((ralts.hp, pika.ep), (4, 2))

    def test_without_an_adjacent_wet_enemy_it_does_not_trigger(self):
        h, pika, squirt, foe = team_link("pikachu", partner="squirtle", route="conductive_network")
        h.set_active(foe.id, F3)
        environment.set_field(h.context(), F3, FieldKind.WET)
        h.act_as(0, skill(h, 0, pika, "thunder_shock", target_tile=F3))
        self.assertEqual((pika.ep, h.state.players[0].fusion.last_triggered_round), (2, 0))
        self.assertNotIn("chain_conducted", h.kinds_of(0))


class TestFireWing(unittest.TestCase):
    def test_the_fire_sides_first_fire_skill_of_the_round_deals_one_more(self):
        h, charm, pidgey, foe = team_link("charmander", red="snorlax", red_tile=F3, partner="pidgey",
                                          route="fire_wing")
        h.act_as(0, skill(h, 0, charm, "ember", target_tile=F3))
        self.assertEqual((foe.hp, charm.hp), (9, 6))                       # 2 + 1 − 护甲 1 = 2，火翼 +1；卡比兽反击 1
        h.act_as(0, skill(h, 0, charm, "ember", target_tile=F3))
        self.assertEqual(foe.hp, 7)                                          # 本轮已触发
        self.assertEqual(h.view(1)["opponent"]["link_id"], "fire_wing")
        h.pass_round()                                                       # 轮末灼烧：卡比兽 7 → 6
        self.assertEqual(foe.hp, 6)
        h.set_actor(0)
        h.act(skill(h, 0, charm, "ember", target_tile=F3))
        self.assertEqual(foe.hp, 3)                                          # 下一轮重新 +1

    def test_every_hit_of_that_one_skill_is_boosted_but_only_fire_skills(self):
        h, charm, pidgey, foe = team_link("charmander", red="snorlax", red_tile=F3, partner="pidgey",
                                          route="fire_wing", ap=20)
        h.learn(charm.id, "flamethrower")
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, G3)
        h.act_as(0, h.action(0, ActionKind.SKILL, unit_id=charm.id, skill_id="smokescreen"))   # 非火技能：不触发
        h.act_as(0, skill(h, 0, pidgey, "gust", target_tile=D2))            # 飞行方的技能：不触发
        self.assertEqual(h.state.players[0].fusion.last_triggered_round, 0)
        h.act_as(0, skill(h, 0, charm, "flamethrower", target_tile=G3))     # 贯穿：两个命中各 +1
        self.assertEqual([e["amount"] for e in h.events_of(0, "damage") if e["skill_id"] == "flamethrower"], [4, 5])
        charm.ep = 3
        h.act_as(0, skill(h, 0, charm, "flamethrower", target_tile=G3))     # 同一轮的第二个火技能：不叠加
        self.assertEqual([e["amount"] for e in h.events_of(0, "damage") if e["skill_id"] == "flamethrower"], [3, 4])

    def test_the_bonus_stacks_with_sunny_weather(self):
        h, charm, pidgey, foe = team_link("charmander", red="snorlax", red_tile=F3, partner="pidgey",
                                          route="fire_wing")
        environment.set_weather(h.context(), Weather.SUN)
        h.act_as(0, skill(h, 0, charm, "ember", target_tile=F3))
        self.assertEqual(foe.hp, 8)                                          # 2 + 1（晴）+ 1（火翼）= 4


class TestOasis(unittest.TestCase):
    def test_wet_applied_by_the_water_side_becomes_grass_instead(self):
        h, squirt, bulba, foe = team_link("squirtle", partner="bulbasaur", route="oasis")
        h.set_active(foe.id, F3)
        h.act_as(0, skill(h, 0, squirt, "water_gun", target_tile=G3))
        tile = h.state.tiles[F3]
        self.assertEqual((foe.hp, tile.field, tile.field_owner), (5, FieldKind.GRASS, 0))
        self.assertEqual(h.events_of(1, "field_created")[0]["field"], "grass")
        self.assertEqual((h.view(1)["opponent"]["link_id"], h.state.players[0].fusion.last_triggered_round), ("oasis", 5))
        h.act_as(0, skill(h, 0, squirt, "water_gun", target_tile=G3))       # 本轮已触发：落回潮湿
        self.assertEqual(h.state.tiles[F3].field, FieldKind.WET)

    def test_it_needs_the_water_side_within_range(self):
        h, squirt, bulba, foe = team_link("squirtle", partner="bulbasaur", route="oasis")
        h.set_active(foe.id, F3)
        h.act_as(0, skill(h, 0, bulba, "vine_whip", target_tile=F3))        # 草方的技能没有潮湿可替换
        self.assertEqual((h.state.tiles[F3].field, h.state.players[0].fusion.last_triggered_round),
                         (FieldKind.NONE, 0))
        h.set_active(bulba.id, E8)                                           # 相距 5：链接不生效
        h.act_as(0, skill(h, 0, squirt, "water_gun", target_tile=G3))
        self.assertEqual((h.state.tiles[F3].field, h.state.players[0].fusion.last_triggered_round),
                         (FieldKind.WET, 0))


class TestOffenseDefense(unittest.TestCase):
    def board(self):
        """蓝方：杰尼龟（防御方，最终站 G4）、利欧路（攻击方，G2）、波波（被瞄准，G3）；红方小火龙在 E3。"""
        h, squirt, riolu, foe = team_link("squirtle", red="charmander", partner="riolu", partner_tile=G2,
                                          route="offense_defense")
        target = h.set_active(h.morph(h.dormant_of(0).id, "pidgey").id, G3)
        h.set_active(squirt.id, G4)
        h.set_active(foe.id, E3)
        riolu.ep = 1
        return h, squirt, riolu, foe, target

    def test_after_the_defender_intercepts_the_attacker_recovers_one_ep(self):
        h, squirt, riolu, foe, target = self.board()
        h.act_as(1, skill(h, 1, foe, "ember", target_tile=G3))
        self.assertEqual((target.hp, squirt.hp, squirt.ep), (6, 8, 1))      # 波波毫发无伤；杰尼龟挨 1 点、花 1 EP
        self.assertEqual(riolu.ep, 2)                                       # 攻击方恢复 1 EP
        self.assertEqual(h.events_of(0, "ep_restored"), [{"unit_id": riolu.id, "amount": 1, "reason": "link"}])
        self.assertEqual(h.state.players[0].fusion.last_triggered_round, 5)

    def test_only_the_defense_member_of_the_link_intercepting_within_range_counts(self):
        h, squirt, riolu, foe, target = self.board()
        onix = h.set_active(h.morph(h.dormant_of(0).id, "onix").id, F3)     # 另一个防御者，格 ID 更小：由它拦截
        h.act_as(1, skill(h, 1, foe, "ember", target_tile=G3))
        self.assertEqual((onix.hp, riolu.ep, h.state.players[0].fusion.last_triggered_round), (9, 1, 0))
        h.set_active(onix.id, B8)
        h.set_active(riolu.id, E8, ep=1)                                    # 攻击方与防御方相距 6
        h.set_actor(1)
        h.act(skill(h, 1, foe, "ember", target_tile=G3))
        self.assertEqual((squirt.ep, riolu.ep, h.state.players[0].fusion.last_triggered_round), (1, 1, 0))


class TestMindNetwork(unittest.TestCase):
    def test_the_support_sides_first_heal_of_its_partner_each_round_heals_one_more(self):
        h, ralts, eevee, foe = team_link("ralts", partner="eevee", partner_tile=G3, route="mind_network")
        pika = h.set_active(h.morph(h.dormant_of(0).id, "pikachu").id, F3)
        eevee.hp = pika.hp = 2
        h.act_as(0, skill(h, 0, ralts, "heal_pulse", target_tile=G3))
        self.assertEqual((eevee.hp, ralts.heal_remainder, ralts.rp), (6, 1, 1))   # 3 + 1；额外那次回复不再触发自己
        self.assertEqual(h.state.players[0].fusion.last_triggered_round, 5)
        h.act_as(0, skill(h, 0, ralts, "heal_pulse", target_tile=F3))
        self.assertEqual((pika.hp, ralts.rp), (5, 1))                            # 不是链接伙伴：没有加成
        eevee.hp = 2
        h.act_as(0, skill(h, 0, ralts, "heal_pulse", target_tile=G3))
        self.assertEqual(eevee.hp, 5)                                            # 本轮已触发


class TestEveryLinkIsImplemented(unittest.TestCase):
    def test_the_links_in_the_data_are_exactly_the_six_verified_above(self):
        """往数据里加链接而这个断言失败，说明还没有为它写实现与测试。"""
        registry = DataRegistry.load()
        self.assertEqual(sorted(registry.fusions), sorted(
            ["conductive_network", "fire_wing", "oasis", "offense_defense", "mind_network", "grow_together"]))


if __name__ == "__main__":
    unittest.main()
