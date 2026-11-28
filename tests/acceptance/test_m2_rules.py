"""M2 规则（非验收编号）：战斗命令的拒绝条件、伤害行动上限、击倒流程与奖励。"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ActionKind, ContentKind, ContributionKind, StatusKind, Terrain, UnitLife
from nexus.core.model_units import StatusInstance
from tests.helpers import duel

C3, D3, E3, F3, G3, H3, I3 = tuple(tile_id(x, 2) for x in range(2, 9))
E1, E4, F4 = tile_id(4, 0), tile_id(4, 3), tile_id(5, 3)


def skill(h, unit, skill_id, tile=None, **extra):
    return h.action(0, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile, **extra)


def basic(h, unit, tile):
    return h.action(0, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile)


def problem(h, action):
    """只用预览判断一条命令会被拒绝的原因（不改状态）。被接受时返回 None。"""
    preview = h.engine.preview(action.actor_player, action)
    return None if preview["accepted"] else preview["error_code"]


def basic_team(blue="pikachu", red="squirtle"):
    """皮卡丘在 E3（额外学会若干技能），敌人在 F3（相邻）。返回 (harness, 皮卡丘, 敌人)。"""
    h, pika, foe = duel(blue, red, E3, F3)
    for skill_id in ("synthesis", "thunderbolt", "help", "rock_slide", "future_sight"):
        h.learn(pika.id, skill_id)
    return h, pika, foe


def enemy_record(h, viewer, unit):
    """viewer 眼中敌方单位 unit 的档案。"""
    token = h.state.players[viewer].token_by_unit[unit.id]
    return next(e for e in h.view(viewer)["enemy_units"] if e["token"] == token)


class TestBasicAttackValidation(unittest.TestCase):
    def test_rejects_non_adjacent_wall_own_tile_and_own_unit(self):
        h, pika, foe = basic_team()
        ally = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, E4)
        h.state.tiles[D3].terrain = Terrain.WALL
        before = state_hash(h.state)

        cases = [(G3, "TARGET_NOT_ADJACENT"), (D3, "ILLEGAL_TARGET"), (E3, "TARGET_NOT_ADJACENT"),
                 (E4, "ILLEGAL_TARGET")]                           # 岩壁、自己、己方单位所在的格
        for tile, code in cases:
            self.assertEqual(problem(h, basic(h, pika, tile)), code)       # E4 上是己方单位
        self.assertEqual(ally.hp, ally.max_hp)
        self.assertEqual(state_hash(h.state), before)

    def test_unknown_dark_tile_is_a_legal_target(self):
        h, pika, foe = basic_team()
        h.set_content(E4, ContentKind.EMPTY)                       # 未清理、未侦察的暗格
        self.assertIsNone(problem(h, basic(h, pika, E4)))
        self.assertIn(basic(h, pika, E4).to_dict(), [a.to_dict() for a in h.legal(0)])


class TestSkillValidation(unittest.TestCase):
    def test_target_rules_per_shape(self):
        h, pika, foe = basic_team()
        h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, E4, ep=3)          # 友军，EP 已满
        h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, E1)                # 视野外：施法者没有它的档案
        h.set_content(D3, ContentKind.EMPTY)                                     # 未知暗格
        h.state.tiles[G3].terrain = Terrain.WALL
        cases = [
            (skill(h, pika, "thunder_shock", I3), "TARGET_OUT_OF_RANGE"),        # 射程 3，打第 4 格
            (skill(h, pika, "thunder_shock", H3), "TARGET_OUT_OF_RANGE"),        # 中间隔着岩壁
            (skill(h, pika, "thunder_shock", F4), "TARGET_OUT_OF_RANGE"),        # 不在同一直线
            (skill(h, pika, "thunder_shock", E3), "TARGET_OUT_OF_RANGE"),        # 自己的格
            (skill(h, pika, "quick_attack", D3), "ILLEGAL_TARGET"),             # 近战只能打已揭示的敌人
            (skill(h, pika, "help", E3), "ILLEGAL_TARGET"),                     # "其他友军"不包括自己
            (skill(h, pika, "help", F3), "ILLEGAL_TARGET"),                     # 敌人不是友军
            (skill(h, pika, "help", E4), "NO_VALID_TARGET"),                    # 友军 EP 已满
            (skill(h, pika, "rock_slide", E4), "ILLEGAL_TARGET"),               # 任意格也不能指向友军
            (skill(h, pika, "rock_slide", G3), "NO_VALID_TARGET"),              # 已清理的空格：无事发生
            (skill(h, pika, "future_sight", target_unit=h.unit(1, "eevee").id), "ILLEGAL_TARGET"),   # 未揭示
            (skill(h, pika, "future_sight", target_unit="T99"), "ILLEGAL_TARGET"),
            (skill(h, pika, "synthesis"), "NO_VALID_TARGET"),                   # 满 HP 回复
        ]
        for action, code in cases:
            self.assertEqual(problem(h, action), code, action.to_dict())
        self.assertIsNone(problem(h, skill(h, pika, "rock_slide", D3)))         # 未知暗格可以打

    def test_skill_must_be_known_and_affordable(self):
        h, pika, foe = duel("charmander", "squirtle", E3, F3)      # 小火龙不会十万伏特
        self.assertEqual(problem(h, skill(h, pika, "thunderbolt", F3)), "SKILL_NOT_KNOWN")
        h.set_ap(0, 1)
        self.assertEqual(problem(h, skill(h, pika, "ember", F3)), "NOT_ENOUGH_AP")
        h.set_ap(0, 6)
        pika.ep = 0
        self.assertEqual(problem(h, skill(h, pika, "ember", F3)), "NOT_ENOUGH_EP")

    def test_sleep_blocks_everything_and_taunt_blocks_only_non_damage_skills(self):
        h, pika, foe = basic_team()
        pika.statuses.append(StatusInstance(kind=StatusKind.SLEEP, source_unit_id=None, remaining=1))
        self.assertEqual(problem(h, skill(h, pika, "thunder_shock", F3)), "STATUS_BLOCKS_ACTION")
        self.assertEqual(problem(h, basic(h, pika, F3)), "STATUS_BLOCKS_ACTION")
        self.assertEqual(problem(h, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3])), "STATUS_BLOCKS_ACTION")
        self.assertEqual([a for a in h.legal(0) if a.unit_id == pika.id], [])

        h, pika, foe = basic_team()
        pika.statuses.append(StatusInstance(kind=StatusKind.TAUNT, source_unit_id=foe.id, remaining=1))
        self.assertEqual(problem(h, skill(h, pika, "synthesis")), "STATUS_BLOCKS_ACTION")
        self.assertIsNone(problem(h, skill(h, pika, "thunder_shock", F3)))

    def test_at_most_two_damage_actions_per_round_counting_basic_attacks(self):
        h, pika, foe = basic_team()
        h.set_ap(0, 9)
        foe.max_hp = foe.hp = 99                                     # 挨三下也不倒
        h.act(basic(h, pika, F3))
        h.set_actor(0)
        h.act(skill(h, pika, "thunder_shock", F3))
        self.assertEqual(pika.damage_action_count, 2)
        h.set_actor(0)                                              # 行动权交还蓝方，再看第三次

        self.assertEqual(problem(h, skill(h, pika, "thunder_shock", F3)), "DAMAGE_ACTION_LIMIT")
        self.assertNotIn("thunder_shock", [a.skill_id for a in h.legal(0) if a.unit_id == pika.id])

        h.pass_round()                                              # 新的一轮重新计数
        h.set_actor(0)
        self.assertIsNone(problem(h, skill(h, pika, "thunder_shock", F3)))


class TestKnockoutAndRewards(unittest.TestCase):
    def test_killer_gets_xp_rp_and_the_ko_is_public(self):
        h, pika, magikarp = duel("pikachu", "magikarp", E3, F3)
        magikarp.hp = 1

        h.act(basic(h, pika, F3))

        self.assertEqual(magikarp.life, UnitLife.DEFEATED)          # 棋子移除
        self.assertIsNone(magikarp.position)
        self.assertIsNone(h.state.tiles[F3].occupant_id)
        self.assertEqual(pika.hp, 6)                               # 被击倒的目标不反击
        self.assertEqual((pika.xp, pika.rp), (1, 2))
        self.assertTrue(pika.contributions & int(ContributionKind.BATTLE))
        self.assertEqual(h.state.players[0].stats.kills, 1)
        self.assertEqual([d["source"] for d in h.events_of(0, "xp_gained")], ["ko"])
        self.assertEqual(h.events_of(1, "xp_gained"), [])           # 奖励只给单位的主人看
        seen = enemy_record(h, 0, magikarp)                        # 击倒公开：对方从此知道它是谁
        self.assertEqual((seen["defeated"], seen["name"], seen["visible"], seen["position"]),
                         (True, "鲤鱼王", False, None))
        knocked = h.events_of(1, "unit_knocked_out")
        self.assertEqual(knocked, [{"unit_id": magikarp.id, "killer_unit_id": pika.id}])
        self.assertTrue(any("鲤鱼王" in text for text in h.texts_of(1)))
        self.assertEqual([a for a in h.legal(1) if a.unit_id == magikarp.id], [])

    def test_counter_can_knock_out_the_attacker(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        pika.hp = 1

        h.act(basic(h, pika, F3))

        self.assertEqual((squirt.hp, pika.life), (8, UnitLife.DEFEATED))
        self.assertEqual((squirt.xp, squirt.rp, h.state.players[1].stats.kills), (1, 2, 1))
        self.assertIsNone(h.state.tiles[E3].occupant_id)

    def test_environment_kill_counts_for_the_opponent_without_unit_rewards(self):
        h, pika, squirt = basic_team()
        pika.hp = 2
        h.set_content(D3, ContentKind.VOLTORB)

        h.act(basic(h, pika, D3))                                  # 雷电球 3 点：皮卡丘倒下

        self.assertEqual(pika.life, UnitLife.DEFEATED)
        self.assertEqual((h.state.players[1].stats.kills, squirt.xp, squirt.rp), (1, 0, 0))
        self.assertEqual(h.events_of(1, "unit_knocked_out"), [{"unit_id": pika.id, "killer_unit_id": None}])
