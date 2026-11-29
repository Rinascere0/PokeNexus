"""已知信息下的预览（M4）：技能覆盖格与伤害估计。

- 覆盖格与引擎的目标解析一致（在没有任何隐藏信息的局面下逐格比对）
- 目标完全已知、且没有任何额外加成时，估计值就是实际伤害
- 护甲未知时给范围；免疫、守住、天气各有断言
- 估计只取决于玩家自己的投影：改动对手的私有真值（护盾），估计不变
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id, within
from nexus.core.engine import forecast
from nexus.core.enums import StatusKind, Weather
from nexus.core.systems import combat_effects, environment, status, targeting
from tests.helpers import duel

B2, C2, D2, E2, F2, G2, E3, F3 = (tile_id(1, 1), tile_id(2, 1), tile_id(3, 1), tile_id(4, 1),
                                  tile_id(5, 1), tile_id(6, 1), tile_id(4, 2), tile_id(5, 2))
FAR = tile_id(8, 6)


def own(h, unit):
    return next(u for u in h.view(0)["own_units"] if u["id"] == unit.id)


def skill_of(h, unit, skill_id):
    return next(s for s in own(h, unit)["skills"] if s["id"] == skill_id)


def enemy(h, foe):
    return next(e for e in h.view(0)["enemy_units"] if e["token"] == h.state.players[0].token_by_unit[foe.id])


def estimate(h, attacker, skill, target):
    return forecast.damage_estimate(h.view(0), h.registry, own(h, attacker), skill, target)


class TestCoveredTiles(unittest.TestCase):
    def test_line_matches_the_engine_and_stops_at_a_known_unit_for_projectiles(self):
        h, pika, foe = duel("pikachu", "squirtle", D2, FAR)         # 第 2 行：右边依次是 E2、F2、G2
        h.set_ap(0, 10)
        skill = skill_of(h, pika, "thunder_shock")
        self.assertEqual(forecast.covered_tiles(h.view(0), own(h, pika), skill, G2), [E2, F2, G2])
        truth = targeting.resolve(h.state, h.registry, pika, h.registry.skills["thunder_shock"], G2, None)
        self.assertEqual(truth.covered, [E2, F2, G2])               # 没有隐藏信息时两者一致
        h.set_active(foe.id, E2)                                    # 相邻的平地：我看得见它
        h.refresh_vision()
        view = h.view(0)
        self.assertEqual(forecast.covered_tiles(view, own(h, pika), skill_of(h, pika, "thunder_shock"), G2),
                         [E2])                                      # 投射：停在已知的单位
        h.learn(pika.id, "flamethrower")
        self.assertEqual(forecast.covered_tiles(view, own(h, pika), skill_of(h, pika, "flamethrower"), G2),
                         [E2, F2, G2])                              # 贯穿：一直到射线尽头

    def test_high_ground_extends_lines_and_blast_is_the_diamond_around_the_caster(self):
        h, pika, foe = duel("pikachu", "eevee", B2, FAR)            # B2 是高台：直线射程 3 + 1
        self.assertEqual(forecast.covered_tiles(h.view(0), own(h, pika), skill_of(h, pika, "thunder_shock"), F2),
                         [C2, D2, E2, F2])
        h, snorlax, foe = duel("snorlax", "eevee", E3, FAR)
        self.assertEqual(forecast.covered_tiles(h.view(0), own(h, snorlax), skill_of(h, snorlax, "slam"), None),
                         within(E3, 1))


class TestDamageEstimate(unittest.TestCase):
    def table(self, blue="pikachu", red="squirtle"):
        h, unit, foe = duel(blue, red, E3, F3)                      # 相邻：身份已知，面板可见
        h.set_ap(0, 10)
        h.set_ap(1, 10)
        return h, unit, foe

    def test_a_fully_known_target_gives_exactly_the_damage_that_is_dealt(self):
        h, pika, foe = self.table()                                 # T14：电击杰尼龟
        before = foe.hp
        expected = estimate(h, pika, skill_of(h, pika, "thunder_shock"), enemy(h, foe))
        self.assertEqual((expected["min"], expected["max"], expected["armor_known"], expected["hp"]),
                         (3, 3, True, foe.hp))
        self.assertEqual(forecast.estimate_text(expected), "预计伤害 3（按已知信息，不含护盾与未知加成）")
        h.act_as(0, h.action(0, ActionKind.SKILL, unit_id=pika.id, skill_id="thunder_shock", target_tile=F3))
        self.assertEqual(before - foe.hp, expected["max"])

    def test_basic_attack_weather_guard_and_immunity(self):
        h, pika, foe = self.table()
        basic = estimate(h, pika, forecast.BASIC_ATTACK, enemy(h, foe))
        self.assertEqual((basic["min"], basic["max"]), (1, 1))       # ATK 2 + 威力 0 − 护甲 1 = 1
        environment.set_weather(h.context(), Weather.SUN)           # 晴天不影响电系，也不影响强袭
        self.assertEqual(estimate(h, pika, forecast.BASIC_ATTACK, enemy(h, foe))["max"], 1)
        self.assertEqual(estimate(h, pika, skill_of(h, pika, "thunder_shock"), enemy(h, foe))["max"], 3)
        status.apply(h.context(), foe, StatusKind.PROTECT)
        guarded = estimate(h, pika, skill_of(h, pika, "thunder_shock"), enemy(h, foe))
        self.assertEqual((guarded["min"], guarded["max"], guarded["guarded"]), (0, 0, True))
        self.assertIn("守住", forecast.estimate_text(guarded))
        h, pika, onix = self.table(red="onix")                       # 大岩蛇：岩石 / 地面，电系免疫
        shock = estimate(h, pika, skill_of(h, pika, "thunder_shock"), enemy(h, onix))
        self.assertEqual((shock["immune"], shock["min"], shock["max"]), (True, 0, 0))
        self.assertIn("免疫", forecast.estimate_text(shock))

    def test_fire_gets_the_weather_bonus_and_an_unknown_armor_gives_a_range(self):
        h, charm, foe = self.table("charmander", "snorlax")          # 卡比兽：护甲 1
        ember = skill_of(h, charm, "ember")
        self.assertEqual(estimate(h, charm, ember, enemy(h, foe))["max"], 2)      # 2 + 1 − 1
        environment.set_weather(h.context(), Weather.SUN)
        self.assertEqual(estimate(h, charm, ember, enemy(h, foe))["max"], 3)      # 晴：火 +1
        record = h.state.players[0].unit_intel[foe.id]
        record.species_known, record.stats = False, None            # 身份未知：护甲只能按公开图鉴估计
        arms = [int(s.stats.arm) for s in h.registry.species.values()]
        ranged = estimate(h, charm, ember, enemy(h, foe))           # 晴天下基础值 4（2 + 2），护甲未知
        self.assertEqual((ranged["min"], ranged["max"], ranged["armor_known"], ranged["hp"]),
                         (max(1, 4 - max(arms)), max(1, 4 - min(arms)), False, None))
        self.assertIn("护甲未知", forecast.estimate_text(ranged))

    def test_the_estimate_never_depends_on_what_the_player_cannot_see(self):
        h, pika, foe = self.table()
        skill = skill_of(h, pika, "thunder_shock")
        before = estimate(h, pika, skill, enemy(h, foe))
        combat_effects.add_shield(h.context(), foe, 2)               # 对手的护盾不在我的投影里
        self.assertEqual(estimate(h, pika, skill, enemy(h, foe)), before)
        self.assertEqual(forecast.enemy_at(h.view(0), F3), (enemy(h, foe), False))
        self.assertEqual(forecast.enemy_at(h.view(0), FAR), (None, False))


if __name__ == "__main__":
    unittest.main()
