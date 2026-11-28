"""M3 验收（成长）：T23 两阶段进化与辉石、T24 进化分支与专精；另含技能槽规则。

面板取自规则书 §8：小火龙 7/2/0/2 → 火恐龙 9/3/0/2 → 喷火龙 11/4/0/2（火 · 飞行，飞行移动）；
伊布 7/1/0/2（一般）→ 火精灵 9/2/0/2（火）/ 水精灵 9/1/1/2（水，水行）/ 雷精灵 9/2/0/3（电）。
XP / RP 的各个来源见 test_m3_growth_sources.py。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.enums import MovementType
from tests.helpers import duel

E3, D3, F3 = tile_id(4, 2), tile_id(3, 2), tile_id(5, 2)
FAR = tile_id(8, 6)


def table(blue, red="squirtle", red_tile=FAR, seed=3, ap=10):
    """干净场地：blue 站 E3，敌人远远地站着；双方 AP 给足，轮到蓝方。"""
    h, unit, foe = duel(blue, red, E3, red_tile, seed=seed)
    h.set_ap(0, ap)
    h.set_ap(1, ap)
    return h, unit, foe


def evolve(h, unit, to, card=None, choice=()):
    return h.action(0, ActionKind.EVOLVE, unit_id=unit.id, route=to, card_instance_id=card,
                    choice_ids=list(choice))


def equip(h, unit, card):
    return h.action(0, ActionKind.PLAY_CARD, unit_id=unit.id, card_instance_id=card)


def learn(h, unit, card, choice=()):
    return h.action(0, ActionKind.LEARN, unit_id=unit.id, card_instance_id=card, choice_ids=list(choice))


def specialize(h, unit, route):
    return h.action(0, ActionKind.SPECIALIZE, unit_id=unit.id, route=route)


def skill_state(unit):
    return list(zip(unit.skills, unit.skill_exclusive))


def own_view(h, unit):
    return next(u for u in h.view(0)["own_units"] if u["id"] == unit.id)


class TestT23TwoStageEvolution(unittest.TestCase):
    def test_first_stage_by_stone_second_by_fragments(self):
        h, charm, foe = table("charmander")
        self.assertEqual((charm.hp, charm.max_hp, charm.atk, charm.arm, charm.mov), (7, 7, 2, 0, 2))
        stone = h.give_card(0, "evolution_stone")
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charmeleon", card=stone))["error_code"], "NOT_ENOUGH_XP")
        charm.xp = 2
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charmeleon"))["error_code"], "NOT_ENOUGH_FRAGMENTS")
        self.assertEqual(h.preview_as(0, evolve(h, charm, "raichu", card=stone))["error_code"], "ILLEGAL_TARGET")
        potion = h.give_card(0, "potion")
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charmeleon", card=potion))["error_code"],
                         "CARD_NOT_IN_HAND")                              # 只能用进化石支付
        charm.hp = 3                                                     # 带伤进化：伤势差保留
        command = evolve(h, charm, "charmeleon", card=stone)
        self.assertEqual(h.preview_as(0, command)["ap"], 2)
        h.act_as(0, command)
        self.assertEqual((charm.species_id, charm.stage, charm.base_species_id), ("charmeleon", 1, "charmander"))
        self.assertEqual((charm.hp, charm.max_hp, charm.atk, charm.arm, charm.mov), (5, 9, 3, 0, 2))
        self.assertEqual(skill_state(charm), [("ember", False), ("smokescreen", False), ("flamethrower", True)])
        self.assertEqual((charm.xp, charm.rp, charm.evolved_round), (0, 1, 1))      # 首次进化 +1 RP
        self.assertIn("growth", own_view(h, charm)["contributions"])
        self.assertIn("evolve:%d" % charm.id, h.state.players[0].xp_keys)
        self.assertEqual((h.state.players[0].ap, charm.active_action_count, h.state.players[0].stats.evolves),
                         (8, 1, 1))
        self.assertEqual((h.state.discard[-1], stone in h.state.players[0].hand), (stone, False))   # 卡进弃牌堆
        self.assertEqual(h.events_of(0, "evolved"), [{
            "unit_id": charm.id, "from_species": "charmander", "to": "charmeleon", "stage": 1,
            "new_skill": "flamethrower", "replaced": None}])
        self.assertIn("火恐龙", h.texts_of(0)[-1])
        self.assertEqual(h.events_of(1, "evolved"), [])                  # 对方看不见它：一无所知
        charm.xp = 3
        h.give_fragments(0, 3)
        h.act_as(0, evolve(h, charm, "charizard"))                       # 第二段：用碎片
        self.assertEqual((charm.species_id, charm.stage, charm.xp, h.state.players[0].fragments),
                         ("charizard", 2, 0, 0))
        self.assertEqual((charm.hp, charm.max_hp, charm.atk), (7, 11, 4))
        self.assertEqual(([t.name for t in charm.types], charm.movement), (["FIRE", "FLYING"], MovementType.FLY))
        self.assertEqual(skill_state(charm)[-1], ("heat_wave", True))
        self.assertEqual((charm.rp, len(h.state.players[0].xp_keys)), (1, 1))   # 第二段不再给 RP（裁定 R-17）
        self.assertEqual((h.state.players[0].ap, charm.active_action_count), (6, 2))
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.GUARD, unit_id=charm.id))["ap"], 2)   # 疲劳 +1
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charizard"))["error_code"], "ILLEGAL_TARGET")

    def test_eviolite_blocks_evolution_until_removed_and_removal_blocks_the_same_round(self):
        h, charm, foe = table("charmander")
        charm.xp = 5
        h.give_fragments(0, 5)
        card = h.give_card(0, "eviolite")
        command = equip(h, charm, card)
        self.assertEqual(h.preview_as(0, command)["ap"], 1)
        h.act_as(0, command)
        self.assertEqual((charm.eviolite, charm.max_hp, charm.hp, charm.rp), (True, 9, 9, 0))   # 辉石不产生 RP
        self.assertEqual((h.state.players[0].ap, h.state.players[0].stats.eviolites, h.state.discard[-1]),
                         (9, 1, card))
        self.assertTrue(own_view(h, charm)["eviolite"])
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charmeleon"))["error_code"], "EVIOLITE_EQUIPPED")
        charm.hp = 2
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.UNEQUIP_EVIOLITE, unit_id=charm.id))["ap"], 1)
        h.act_as(0, h.action(0, ActionKind.UNEQUIP_EVIOLITE, unit_id=charm.id))
        self.assertEqual((charm.eviolite, charm.max_hp, charm.hp, charm.eviolite_removed_round), (False, 7, 2, 1))
        self.assertEqual(h.preview_as(0, evolve(h, charm, "charmeleon"))["error_code"], "EVIOLITE_JUST_REMOVED")
        self.assertEqual((h.state.discard.count(card), card in h.state.players[0].hand), (1, False))   # 不退卡
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.UNEQUIP_EVIOLITE, unit_id=charm.id))["error_code"],
                         "NOT_EQUIPPED")
        h.pass_round()                                                    # 下一轮就能进化了
        h.act_as(0, evolve(h, charm, "charmeleon"))
        self.assertEqual((charm.species_id, charm.max_hp), ("charmeleon", 9))
        h.act_as(0, equip(h, charm, h.give_card(0, "eviolite")))         # 火恐龙还能进化：可以再装备
        self.assertEqual((charm.max_hp, charm.hp), (11, 6))
        charm.hp = 11
        h.act_as(0, h.action(0, ActionKind.UNEQUIP_EVIOLITE, unit_id=charm.id))
        self.assertEqual((charm.max_hp, charm.hp), (9, 9))               # 当前 HP 截断到新上限

    def test_eviolite_needs_an_active_unit_that_can_still_evolve(self):
        h, snorlax, foe = table("snorlax")
        card = h.give_card(0, "eviolite")
        self.assertEqual(h.preview_as(0, equip(h, snorlax, card))["error_code"], "NO_VALID_TARGET")   # 不能进化
        self.assertEqual(h.preview_as(0, equip(h, h.dormant_of(0), card))["error_code"], "ILLEGAL_TARGET")
        h, charm, foe = table("charmander")
        h.act_as(0, equip(h, charm, h.give_card(0, "eviolite")))
        self.assertEqual(h.preview_as(0, equip(h, charm, h.give_card(0, "eviolite")))["error_code"],
                         "NO_VALID_TARGET")                              # 每单位最多一件
        self.assertEqual(h.preview_as(0, equip(h, charm, h.give_card(0, "evolution_stone")))["error_code"],
                         "USE_EVOLVE")
        self.assertEqual(h.preview_as(0, equip(h, charm, h.give_card(0, "tm_protect")))["error_code"], "USE_LEARN")
        self.assertEqual((len(h.state.players[0].hand), h.state.players[0].ap), (7, 9))   # 拒绝不消耗、不扣费
        self.assertEqual(h.preview_as(0, equip(h, charm, 999))["error_code"], "CARD_NOT_IN_HAND")


class TestT24BranchesAndSpecialization(unittest.TestCase):
    def test_eevee_takes_any_of_the_three_branches(self):
        h, eevee, foe = table("eevee", ap=6)
        second = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, D3)
        third = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, F3)
        h.give_fragments(0, 6)
        for unit in (eevee, second, third):
            unit.xp = 2
        self.assertEqual([e["to"] for e in own_view(h, eevee)["evolves"]], ["flareon", "vaporeon", "jolteon"])
        h.act_as(0, evolve(h, eevee, "flareon"))
        h.act_as(0, evolve(h, second, "vaporeon"))
        h.act_as(0, evolve(h, third, "jolteon"))
        self.assertEqual(([t.name for t in eevee.types], eevee.movement, (eevee.hp, eevee.atk, eevee.arm, eevee.mov)),
                         (["FIRE"], MovementType.LAND, (9, 2, 0, 2)))
        self.assertEqual(([t.name for t in second.types], second.movement,
                          (second.hp, second.atk, second.arm, second.mov)), (["WATER"], MovementType.WATER_WALK, (9, 1, 1, 2)))
        self.assertEqual(([t.name for t in third.types], third.movement,
                          (third.hp, third.atk, third.arm, third.mov)), (["ELECTRIC"], MovementType.LAND, (9, 2, 0, 3)))
        self.assertEqual([u.skills[-1] for u in (eevee, second, third)], ["flamethrower", "water_pulse", "thunderbolt"])
        self.assertEqual([u.rp for u in (eevee, second, third)], [1, 1, 1])   # 每只单位各自首次进化
        self.assertEqual((h.state.players[0].ap, h.state.players[0].fragments), (0, 0))

    def test_specialization_is_once_per_unit_costs_two_xp_two_fragments_two_ap(self):
        h, eevee, foe = table("eevee", ap=6)
        other = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, F3)
        command = specialize(h, eevee, "atk")
        self.assertEqual(h.preview_as(0, command)["error_code"], "NOT_ENOUGH_XP")
        eevee.xp = 2
        h.give_fragments(0, 1)
        self.assertEqual(h.preview_as(0, command)["error_code"], "NOT_ENOUGH_FRAGMENTS")
        eevee.xp = 4
        h.give_fragments(0, 5)
        self.assertEqual(h.preview_as(0, specialize(h, eevee, "speed"))["error_code"], "ILLEGAL_TARGET")
        self.assertEqual(h.preview_as(0, command)["ap"], 2)
        h.act_as(0, command)
        self.assertEqual((eevee.atk, eevee.xp, h.state.players[0].fragments, eevee.specialized, eevee.specialization),
                         (2, 2, 4, True, "atk"))
        self.assertEqual((h.state.players[0].ap, eevee.rp), (4, 0))       # 专精不产生 RP
        for route in ("atk", "arm", "ep"):
            self.assertEqual(h.preview_as(0, specialize(h, eevee, route))["error_code"], "ALREADY_SPECIALIZED")
        h.act_as(0, evolve(h, eevee, "flareon"))                         # 专精与进化并存：数值各算一次
        self.assertEqual(eevee.atk, 3)
        other.xp = 2
        self.assertEqual((other.max_ep, other.ep), (3, 2))
        h.act_as(0, specialize(h, other, "ep"))
        self.assertEqual((other.max_ep, other.ep), (4, 2))               # EP 上限 +1，不立即补 EP


class TestSkillSlots(unittest.TestCase):
    def test_learning_machine_fills_a_free_slot_or_replaces_a_non_exclusive_skill(self):
        h, ralts, foe = table("ralts", ap=6)
        protect, agility, ball = (h.give_card(0, card) for card in ("tm_protect", "tm_agility", "tm_energy_ball"))
        h.act_as(0, learn(h, ralts, protect))
        self.assertEqual(skill_state(ralts), [("confusion", False), ("heal_pulse", False), ("protect", False)])
        self.assertEqual(h.events_of(0, "skill_learned"), [{"unit_id": ralts.id, "skill_id": "protect", "replaced": None}])
        self.assertEqual(h.preview_as(0, learn(h, ralts, h.give_card(0, "tm_protect")))["error_code"], "ALREADY_KNOWN")
        self.assertEqual(h.preview_as(0, learn(h, ralts, agility))["error_code"], "SKILL_SLOTS_FULL")   # 基础 3 槽已满
        self.assertEqual(h.preview_as(0, learn(h, ralts, agility, ["replace:tackle"]))["error_code"], "SKILL_NOT_KNOWN")
        self.assertEqual(h.preview_as(0, learn(h, ralts, agility, ["replace:confusion"]))["error_code"],
                         "NO_DAMAGE_SKILL")                               # 替换后没有伤害技能了
        self.assertEqual((agility in h.state.players[0].hand, h.state.discard.count(agility)), (True, 0))
        h.act_as(0, learn(h, ralts, agility, ["replace:heal_pulse"]))
        self.assertEqual(skill_state(ralts), [("confusion", False), ("protect", False), ("agility", False)])
        self.assertEqual(h.events_of(0, "skill_learned"),
                         [{"unit_id": ralts.id, "skill_id": "agility", "replaced": "heal_pulse"}])
        self.assertEqual((h.state.discard.count(protect), h.state.discard.count(agility)), (1, 1))   # 成功才消耗
        h.act_as(0, learn(h, ralts, ball, ["replace:confusion"]))        # 学习机自己就是伤害技能：可以替掉唯一的伤害技能
        self.assertEqual(skill_state(ralts), [("protect", False), ("agility", False), ("energy_ball", False)])
        self.assertEqual(h.preview_as(0, learn(h, ralts, h.give_card(0, "tm_protect")))["error_code"], "ALREADY_KNOWN")

    def test_evolution_always_brings_its_exclusive_skill(self):
        h, pika, foe = table("pikachu", ap=6)
        h.act_as(0, learn(h, pika, h.give_card(0, "tm_protect")))        # 基础形态 3 槽学满
        pika.xp = 2
        h.give_fragments(0, 4)
        h.act_as(0, evolve(h, pika, "raichu"))                           # 进化后 4 槽：新技能直接落进空位
        self.assertEqual(skill_state(pika), [("thunder_shock", False), ("quick_attack", False), ("protect", False),
                                             ("thunderbolt", True)])
        h, squirt, foe = table("wartortle", ap=6)
        squirt.skill_exclusive = [False, False, True]                     # 水之波动是它进化得到的专属技能
        h.act_as(0, learn(h, squirt, h.give_card(0, "tm_protect")))      # 进化形态 4 槽学满
        squirt.xp = 3
        h.give_fragments(0, 5)
        self.assertEqual(h.preview_as(0, evolve(h, squirt, "blastoise"))["error_code"], "SKILL_SLOTS_FULL")
        self.assertEqual(h.preview_as(0, evolve(h, squirt, "blastoise", choice=["replace:water_pulse"]))["error_code"],
                         "EXCLUSIVE_SKILL")
        self.assertEqual(h.preview_as(0, evolve(h, squirt, "blastoise",
                                                 choice=["replace:withdraw", "replace:protect"]))["error_code"],
                         "ILLEGAL_CHOICE")
        self.assertEqual((squirt.species_id, h.state.players[0].fragments), ("wartortle", 5))   # 拒绝不扣碎片
        h.act_as(0, evolve(h, squirt, "blastoise", choice=["replace:withdraw"]))
        self.assertEqual(skill_state(squirt), [("water_gun", False), ("water_pulse", True), ("protect", False),
                                               ("hydro_pump", True)])
        self.assertEqual(h.events_of(0, "evolved")[0]["replaced"], "withdraw")
        self.assertEqual(h.preview_as(0, learn(h, squirt, h.give_card(0, "tm_agility"),
                                                ["replace:hydro_pump"]))["error_code"], "EXCLUSIVE_SKILL")


if __name__ == "__main__":
    unittest.main()
