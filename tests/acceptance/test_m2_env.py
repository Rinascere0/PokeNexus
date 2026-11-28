"""M2 验收（环境与延迟）：T28 雨天、潮湿、电传导；五种局部场地；T37 预知未来。"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.engine.context import RuleContext
from nexus.core.enums import ActionKind, FieldKind, MovementType, Terrain, UnitLife, Weather
from nexus.core.systems import board, environment, status
from tests.helpers import duel

E3, F3, G3, H3 = tile_id(4, 2), tile_id(5, 2), tile_id(6, 2), tile_id(7, 2)
C3 = tile_id(2, 2)
D4, E4, F4, G4, H4 = tile_id(3, 3), tile_id(4, 3), tile_id(5, 3), tile_id(6, 3), tile_id(7, 3)
FIRE, WET, SMOKE, ICE, GRASS, NONE = (FieldKind.FIRE, FieldKind.WET, FieldKind.SMOKE,
                                     FieldKind.ICE, FieldKind.GRASS, FieldKind.NONE)


def skill(h, player, unit, skill_id, tile=None, **extra):
    return h.act(h.action(player, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile, **extra))


def basic(h, player, unit, tile):
    return h.act(h.action(player, ActionKind.BASIC_ATTACK, unit_id=unit.id, target_tile=tile))


def put_field(h, tile, kind, remaining=2):
    h.state.tiles[tile].field = kind
    h.state.tiles[tile].field_remaining = remaining


def test_context(h):
    return RuleContext(h.state, h.registry, 0, h.state.action_id, "TEST")


def visible_to(h, viewer, unit):
    """敌方单位 unit 在 viewer 眼中是否可见（按令牌查它的档案）。"""
    token = h.state.players[viewer].token_by_unit[unit.id]
    return next(e for e in h.view(viewer)["enemy_units"] if e["token"] == token)["visible"]


def red_unit(h, species, tile):
    """再给红方放一只指定形态的激活单位。"""
    return h.set_active(h.morph(h.dormant_of(1).id, species).id, tile, ep=3)


class TestT28Weather(unittest.TestCase):
    def test_T28_one_weather_at_a_time_and_rain_clears_fire(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        ctx = test_context(h)
        put_field(h, F3, FIRE)
        put_field(h, G3, FIRE)

        environment.set_weather(ctx, Weather.SUN)
        self.assertEqual((h.state.weather, h.state.weather_remaining), (Weather.SUN, 2))
        self.assertEqual([h.state.tiles[t].field for t in (F3, G3)], [FIRE, FIRE])   # 晴天不清火

        environment.set_weather(ctx, Weather.RAIN)            # 同一时间只有一种天气
        self.assertEqual(h.state.weather, Weather.RAIN)
        self.assertEqual([h.state.tiles[t].field for t in (F3, G3)], [NONE, NONE])  # 下雨立即清除火焰
        self.assertEqual([ev.kind for ev in ctx.events],
                         ["weather_changed", "field_expired", "field_expired", "weather_changed"])

        environment.round_end(ctx)
        self.assertEqual(h.state.weather, Weather.RAIN)       # 持续 2 次轮末
        environment.round_end(ctx)
        self.assertEqual(h.state.weather, Weather.NONE)

    def test_T28_weather_shifts_fire_and_water_skill_power(self):
        h, charmander, squirt = duel("charmander", "squirtle", E3, G3)
        h.state.weather = Weather.SUN
        skill(h, 0, charmander, "ember", G3)
        self.assertEqual(squirt.hp, 7)                        # 晴：火 +1 → 2 + 2 − 1 − 1 = 2

        h, squirt, pika = duel("squirtle", "pikachu", E3, G3)
        h.state.weather = Weather.SUN
        skill(h, 0, squirt, "water_gun", G3)
        self.assertEqual(pika.hp, 5)                          # 晴：水 −1 → 1 + 0 − 0 = 1

        h, charmander, squirt = duel("charmander", "squirtle", E3, F3)
        h.state.weather = Weather.RAIN
        skill(h, 0, charmander, "ember", F3)
        self.assertEqual((squirt.hp, charmander.hp), (8, 6))  # 雨：火 −1 → 最低 1；相邻的杰尼龟反击 1

    def test_T28_weather_does_not_touch_basic_attacks(self):
        h, magikarp, pika = duel("magikarp", "pikachu", E3, F3)
        h.state.weather = Weather.RAIN
        basic(h, 0, magikarp, F3)
        self.assertEqual(pika.hp, 5)                          # 强袭不是技能：ATK 1 + 0 − 0 = 1


class TestT28Conduction(unittest.TestCase):
    def test_T28_electric_on_wet_target_conducts_fixed_1_without_counter(self):
        # 杰尼龟在皮卡丘正下方 E4 挨电击；鲤鱼王在与皮卡丘**相邻**的 D4 上吃传导
        h, pika, squirt = duel("pikachu", "squirtle", E3, E4)
        magikarp = red_unit(h, "magikarp", D4)                           # 水行单位可以站在水格上
        put_field(h, E4, WET)
        put_field(h, D4, WET)

        skill(h, 0, pika, "thunder_shock", E4)

        self.assertEqual((squirt.hp, magikarp.hp), (6, 4))             # 电击 3；传导固定 1
        self.assertEqual((magikarp.reaction_used, magikarp.ep), (False, 3))   # 连锁不触发反击
        self.assertEqual((squirt.reaction_used, squirt.ep, pika.hp), (True, 2, 5))   # 受击者的普通反击：1 点
        self.assertEqual(len(h.raw_events_of("chain_conducted")), 1)
        self.assertEqual((h.state.players[0].stats.damage_dealt, h.state.players[1].stats.damage_taken), (4, 4))

    def test_T28_at_most_one_chain_per_command_even_with_piercing(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        h.learn(pika.id, "thunderbolt")                       # 十万伏特：直线 4 贯穿
        charmander = red_unit(h, "charmander", G3)
        snorlax = red_unit(h, "snorlax", H3)
        for tile in (F3, G3, H3):
            put_field(h, tile, WET)

        skill(h, 0, pika, "thunderbolt", H3)

        self.assertEqual(len(h.raw_events_of("chain_conducted")), 1)     # 三个潮湿目标，只连锁一次
        self.assertEqual((squirt.hp, charmander.hp, snorlax.hp), (5, 2, 9))   # 4；4 + 传导 1；3
        self.assertEqual(pika.hp, 5)                                      # 只有相邻的杰尼龟普通反击

    def test_T28_no_conduction_without_wet(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, E4)
        magikarp = red_unit(h, "magikarp", D4)                           # 摆位同上，但格上没有潮湿

        skill(h, 0, pika, "thunder_shock", E4)

        self.assertEqual((squirt.hp, magikarp.hp), (6, 5))             # 只有电击本身的 3 点
        self.assertEqual(h.raw_events_of("chain_conducted"), [])


class TestFieldEffects(unittest.TestCase):
    def test_water_skill_wets_every_covered_tile_and_replaces_fire(self):
        h, squirt, pika = duel("squirtle", "pikachu", E3, G3)
        put_field(h, F3, FIRE)

        skill(h, 0, squirt, "water_gun", G3)

        self.assertEqual([h.state.tiles[t].field for t in (F3, G3, H3)], [WET, WET, NONE])   # 射线之外的 H3 不潮湿
        self.assertEqual(h.state.tiles[F3].field_remaining, 2)
        self.assertEqual(pika.hp, 4)
        self.assertEqual(h.view(1)["tiles"][F3]["field"], {"kind": "wet", "owner": 0, "remaining": 2})  # 场地公开

    def test_fire_burns_on_entry_and_at_round_end_but_once_per_round(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        put_field(h, F3, FIRE)

        h.act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3]))
        self.assertEqual((pika.hp, pika.position), (5, F3))          # 进入火焰格：固定 1
        h.pass_round()
        self.assertEqual(pika.hp, 5)                                 # 同一轮不重复烧
        h.pass_round()
        self.assertEqual((pika.hp, h.state.tiles[F3].field), (4, NONE))   # 第 2 轮末再烧一次，随后火焰到期

    def test_fire_damage_is_absorbed_by_shield(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        put_field(h, F3, FIRE)
        pika.shield = 2

        h.act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3]))

        self.assertEqual((pika.hp, pika.shield), (6, 1))

    def test_smoke_hides_like_grass_for_two_round_ends(self):
        h, charmander, squirt = duel("charmander", "squirtle", C3, E3)   # 相距 2：原本看得见
        self.assertTrue(visible_to(h, 1, charmander))

        skill(h, 0, charmander, "smokescreen", None)

        self.assertEqual((h.state.tiles[C3].field, h.state.tiles[C3].field_remaining), (SMOKE, 2))   # 烟幕：烟雾 2 轮末
        self.assertFalse(visible_to(h, 1, charmander))                   # 烟雾里按草丛规则隐藏
        self.assertEqual(h.view(1)["tiles"][C3]["field"]["kind"], "smoke")
        h.pass_round()
        self.assertFalse(visible_to(h, 1, charmander))
        h.pass_round()
        self.assertTrue(visible_to(h, 1, charmander))                    # 两次轮末后烟雾消失

    def test_attacking_exposes_a_hidden_unit_until_round_end(self):
        h, charmander, squirt = duel("charmander", "squirtle", C3, E3)
        skill(h, 0, charmander, "smokescreen", None)
        self.assertFalse(visible_to(h, 1, charmander))

        h.set_actor(0)
        skill(h, 0, charmander, "ember", E3)                             # 从烟雾里出手：主动暴露

        self.assertEqual(squirt.hp, 8)
        self.assertTrue(visible_to(h, 1, charmander))
        h.pass_round()
        self.assertFalse(visible_to(h, 1, charmander))                    # 轮末之后重新隐蔽

    def test_grass_field_heals_at_round_end(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        put_field(h, E3, GRASS)
        pika.hp = 4

        status.round_end_tick(test_context(h))

        self.assertEqual(pika.hp, 5)
        self.assertEqual(h.state.players[0].stats.heals, 1)

    def test_ice_lets_land_units_stand_on_water_and_relocates_them_when_it_melts(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        self.assertEqual(h.state.tiles[F4].terrain, Terrain.WATER)
        self.assertFalse(board.can_stand(MovementType.LAND, Terrain.WATER))
        self.assertTrue(board.can_stand(MovementType.LAND, Terrain.WATER, ICE))
        put_field(h, F4, ICE, remaining=1)
        h.set_active(pika.id, F4)                                        # 真值直改：站在冰面上

        environment.round_end(test_context(h))                           # 冰面到期

        self.assertEqual(pika.position, F3)                              # 最近的合法已清理空格（距离、再按格 ID）

    def test_unit_on_melting_ice_is_defeated_when_nowhere_to_go(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, H4)
        for tile in h.state.tiles:                                       # 整张棋盘都是水：无格可去
            tile.terrain = Terrain.WATER
        put_field(h, F4, ICE, remaining=1)
        h.set_active(pika.id, F4)

        environment.round_end(test_context(h))

        self.assertEqual(pika.life, UnitLife.DEFEATED)                    # 被环境击倒
        self.assertEqual((h.state.tiles[F4].occupant_id, h.state.players[1].stats.kills), (None, 1))


class TestT37FutureSight(unittest.TestCase):
    def _cast(self):
        h, ralts, pika = duel("ralts", "pikachu", E3, G3)                # 全图锁定：施法者能看到目标即可
        h.learn(ralts.id, "future_sight")
        # 距离 2 的敌人只识别了阵营与位置：视图里没有它的单位 ID，只能用令牌锁定
        token = h.state.players[0].token_by_unit[pika.id]
        action = h.action(0, ActionKind.SKILL, unit_id=ralts.id, skill_id="future_sight", target_unit=token)
        self.assertEqual(h.engine.preview(0, action)["ep"], 3)
        h.act(action)
        return h, ralts, pika, token

    def test_T37_resolves_at_next_round_start_without_counter(self):
        h, ralts, pika, token = self._cast()

        self.assertEqual((pika.hp, ralts.ep, h.state.players[0].ap, ralts.damage_action_count), (6, 0, 2, 1))
        entry = h.state.delayed[0]                                       # 施放时的快照
        self.assertEqual((entry.caster_id, entry.target_unit_id, entry.target_tile, entry.due_round, entry.atk, entry.power),
                         (ralts.id, pika.id, G3, 2, 1, 2))
        self.assertEqual(h.view(0)["world"]["delayed"], [{              # 施法者：己方给 ID，敌人给令牌
            "caster": ralts.id, "target": token, "target_is_own": False, "tile": G3,
            "skill_id": "future_sight", "due_round": 2}])
        seen_by_red = h.view(1)["world"]["delayed"][0]                   # 目标的主人知道被谁锁定、在哪
        self.assertEqual((seen_by_red["caster"], seen_by_red["target"], seen_by_red["target_is_own"], seen_by_red["tile"]),
                         (h.state.players[1].token_by_unit[ralts.id], pika.id, True, G3))
        self.assertTrue(any("预知未来" in text for text in h.texts_of(1)))

        h.pass_round()                                                   # 第 2 轮开始时结算

        self.assertEqual((pika.hp, pika.reaction_used, ralts.hp), (3, False, 6))   # ATK 1 + 威力 2；不触发反击
        self.assertEqual(h.state.delayed, [])
        self.assertEqual(h.events_of(0, "delayed_resolved"), h.events_of(1, "delayed_resolved"))

    def test_T37_misses_if_target_leaves_its_tile(self):
        h, ralts, pika, _token = self._cast()
        h.set_actor(1)
        h.act(h.action(1, ActionKind.MOVE, unit_id=pika.id, path=[G4]))

        h.pass_round()

        self.assertEqual(pika.hp, 6)
        self.assertEqual(len(h.events_of(0, "delayed_missed")), 1)
        self.assertTrue(any("落空" in text for text in h.texts_of(0)))

    def test_T37_still_resolves_after_caster_dies(self):
        h, ralts, pika, _token = self._cast()
        squirt = red_unit(h, "squirtle", E4)
        ralts.hp = 1
        h.set_actor(1)
        basic(h, 1, squirt, E3)                                          # 施法者被击倒
        self.assertEqual(ralts.life, UnitLife.DEFEATED)
        self.assertEqual(len(h.state.delayed), 1)                        # 登记不随施法者死亡取消

        h.pass_round()

        self.assertEqual(pika.hp, 3)                                     # 照常结算
        self.assertEqual(h.state.delayed, [])
