"""目标解析（systems/targeting.py）单元测试：六种形状、投射与贯穿、岩壁与高台、命中快照的顺序。

标准地图上没有岩壁，所以"岩壁阻断"用例直接把一格的地形改成岩壁（真值直改）。
"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.enums import ContentKind, Terrain
from nexus.core.systems import targeting
from tests.helpers import Harness

B2, B3, C2, D2, D3, E2, E3, F3, G3, H3, I3 = (
    tile_id(1, 1), tile_id(1, 2), tile_id(2, 1), tile_id(3, 1), tile_id(3, 2), tile_id(4, 1),
    tile_id(4, 2), tile_id(5, 2), tile_id(6, 2), tile_id(7, 2), tile_id(8, 2))
E4, F4 = tile_id(4, 3), tile_id(5, 3)
REG = DataRegistry.load()


class TestTargeting(unittest.TestCase):
    def setUp(self):
        self.h = Harness(3).arena()
        self.caster = self.h.set_active(self.h.morph(self.h.dormant_of(0).id, "pikachu").id, E3, ep=3)
        self.enemy = self.h.morph(self.h.dormant_of(1).id, "eevee")       # 还没放上棋盘

    def resolve(self, skill_id, tile=None, unit=None):
        return targeting.resolve(self.h.state, self.h.registry, self.caster, REG.skills[skill_id], tile, unit)

    @staticmethod
    def summary(snapshot):
        return ([(hit.tile, hit.unit_id, hit.content_kind.name) for hit in snapshot.hits],
                list(snapshot.covered), snapshot.direction, snapshot.ray_end)

    def test_melee_covers_exactly_the_chosen_tile(self):
        self.h.set_active(self.enemy.id, F3)
        self.assertEqual(self.summary(self.resolve("quick_attack", F3)), ([(F3, self.enemy.id, "NONE")], [F3], None, None))
        self.assertEqual(self.summary(self.resolve("quick_attack", G3)), ([], [G3], None, None))   # 空格：没有命中

    def test_projectile_stops_at_the_first_unit_but_passes_resources(self):
        other = self.h.set_active(self.h.morph(self.h.dormant_of(1, 1).id, "eevee").id, H3)   # 先占住另一只单位
        self.h.set_item(F3, "potion")                                     # 资源：被命中，但不挡住投射
        self.h.set_dormant(self.enemy.id, G3)                             # 休眠单位也挡住投射

        snapshot = self.resolve("thunder_shock", I3)                      # 玩家瞄准了更远的 I3

        self.assertEqual(self.summary(snapshot), ([(F3, None, "ITEM"), (G3, self.enemy.id, "DORMANT_UNIT")],
                                                 [F3, G3], 2, G3))
        self.assertEqual(other.hp, other.max_hp)

    def test_piercing_passes_through_every_unit(self):
        first = self.h.set_active(self.enemy.id, F3)
        second = self.h.set_active(self.h.morph(self.h.dormant_of(1).id, "eevee").id, H3)

        snapshot = self.resolve("thunderbolt", I3)

        self.assertEqual(self.summary(snapshot), ([(F3, first.id, "NONE"), (H3, second.id, "NONE")],
                                                 [F3, G3, H3, I3], 2, I3))

    def test_line_length_is_the_chosen_tile_and_never_exceeds_the_range(self):
        self.assertEqual(self.resolve("thunder_shock", F3).covered, [F3])            # 只打一格：射线就一格
        self.assertEqual(self.resolve("thunder_shock", H3).covered, [F3, G3, H3])    # 打满射程 3
        self.assertEqual(self.resolve("thunder_shock", I3).covered, [F3, G3, H3])    # 瞄准射程之外：截到射程
        self.assertEqual(self.summary(self.resolve("thunder_shock", E2)), ([], [E2], 0, E2))   # 竖直方向

    def test_diagonal_or_own_tile_is_not_a_line(self):
        for tile in (F4, E3):                                    # F4 与 E3 斜对；E3 是施法者自己
            self.assertEqual(self.summary(self.resolve("thunder_shock", tile)), ([], [], None, None))

    def test_high_platform_extends_line_range_by_one(self):
        self.assertEqual(targeting.skill_range(self.h.state, self.caster, self.h.registry, REG.skills["thunder_shock"]), 3)
        self.h.set_active(self.caster.id, B2)                            # B2 是高台
        skill = REG.skills["thunder_shock"]
        self.assertEqual(targeting.skill_range(self.h.state, self.caster, self.h.registry, skill), 4)
        self.assertEqual(self.resolve("thunder_shock", tile_id(5, 1)).covered, [C2, D2, E2, tile_id(5, 1)])

    def test_wall_stops_the_ray_and_is_not_covered(self):
        self.h.set_active(self.enemy.id, H3)
        self.h.state.tiles[G3].terrain = Terrain.WALL

        snapshot = self.resolve("thunderbolt", I3)

        self.assertEqual(self.summary(snapshot), ([], [F3], 2, F3))

    def test_blast_covers_every_tile_within_range_except_the_caster_in_tile_order(self):
        from nexus.core.constants import neighbors, within
        self.assertEqual(self.resolve("slam").covered, list(neighbors(E3)))
        self.assertEqual(self.resolve("heat_wave").covered, within(E3, 2))
        self.assertNotIn(E3, self.resolve("heat_wave").covered)

    def test_blast_hits_units_and_dark_contents_each_once(self):
        left = self.h.set_active(self.enemy.id, D3)
        right = self.h.set_active(self.h.morph(self.h.dormant_of(1).id, "eevee").id, F3)
        ally = self.h.set_active(self.h.morph(self.h.dormant_of(0).id, "eevee").id, E4)      # 友军也在快照里（结算时免伤）
        self.h.set_content(E2, ContentKind.FRAGMENT)

        snapshot = self.resolve("slam")

        self.assertEqual([(hit.tile, hit.unit_id) for hit in snapshot.hits],
                         [(E2, None), (D3, left.id), (F3, right.id), (E4, ally.id)])     # 格 ID 升序，各一次

    def test_hits_are_sorted_by_tile_even_when_the_ray_runs_the_other_way(self):
        far = self.h.set_active(self.enemy.id, B3)
        near = self.h.set_active(self.h.morph(self.h.dormant_of(1).id, "eevee").id, D3)

        snapshot = self.resolve("thunderbolt", B3)                       # 向左：先经过 D3，后到 B3

        self.assertEqual([(hit.tile, hit.unit_id) for hit in snapshot.hits], [(B3, far.id), (D3, near.id)])
        self.assertEqual((snapshot.direction, snapshot.ray_end), (1, B3))

    def test_target_shape_covers_only_the_chosen_tile(self):
        self.h.set_active(self.enemy.id, G3)
        self.h.set_active(self.h.morph(self.h.dormant_of(1).id, "eevee").id, H3)

        self.assertEqual(self.summary(self.resolve("hex", G3))[0], [(G3, self.enemy.id, "NONE")])

    def test_global_resolves_tokens_to_units(self):
        far = self.h.set_active(self.enemy.id, G3)                       # 在视野内：施法者拿到了它的令牌
        self.h.refresh_vision()
        state = self.h.state
        token = state.players[0].token_by_unit[far.id]

        unit_id = targeting.resolve_unit_ref(state, 0, token)

        self.assertEqual(unit_id, far.id)
        self.assertEqual(targeting.resolve_unit_ref(state, 0, far.id), far.id)       # 已揭示的单位也可以直接给 ID
        self.assertIsNone(targeting.resolve_unit_ref(state, 0, "T99"))
        self.assertEqual(self.summary(self.resolve("future_sight", None, unit_id)),
                         ([(G3, far.id, "NONE")], [G3], None, None))
