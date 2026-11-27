"""任务 0.2：枚举与坐标常量。"""

import unittest

from nexus.core import constants as C
from nexus.core.enums import ActionKind, Phase, enum_from_name, enum_name


class TestCoordinates(unittest.TestCase):
    def test_tile_id_roundtrip(self):
        for y in range(9):
            for x in range(9):
                t = C.tile_id(x, y)
                self.assertEqual((C.tile_x(t), C.tile_y(t)), (x, y))

    def test_tile_id_formula(self):
        self.assertEqual(C.tile_id(0, 0), 0)     # A1
        self.assertEqual(C.tile_id(8, 8), 80)    # I9
        self.assertEqual(C.tile_id(4, 0), 4)     # E1 蓝方核心
        self.assertEqual(C.tile_id(4, 8), 76)    # E9 红方核心
        self.assertEqual(C.tile_id(2, 4), 38)    # C5 遗迹
        self.assertEqual(C.tile_id(4, 4), 40)    # E5 中央遗迹
        self.assertEqual(C.tile_id(6, 4), 42)    # G5 遗迹

    def test_neighbor_order_is_up_left_right_down(self):
        # E5 (40)：上 E4、左 D5、右 F5、下 E6
        self.assertEqual(C.neighbors(40), (31, 39, 41, 49))

    def test_neighbors_filter_out_of_bounds(self):
        self.assertEqual(C.neighbors(0), (1, 9))          # A1：左、上越界
        self.assertEqual(C.neighbors(80), (71, 79))       # I9：右、下越界

    def test_manhattan(self):
        self.assertEqual(C.manhattan(0, 80), 16)
        self.assertEqual(C.manhattan(40, 40), 0)
        self.assertEqual(C.manhattan(31, 41), 2)          # E4 -> F5：1+1
        self.assertEqual(C.manhattan(4, 76), 8)           # E1 -> E9

    def test_within_sorted_and_excludes_self(self):
        got = C.within(40, 1)
        self.assertEqual(got, [31, 39, 41, 49])
        self.assertEqual(C.within(0, 2), [1, 2, 9, 10, 18])   # 角落只有 5 格在 2 距离内
        self.assertEqual(len(C.within(40, 2)), 12)
        self.assertIn(40, C.within(40, 0, include_self=True))
        self.assertEqual(C.within(40, 0), [])

    def test_ring(self):
        self.assertEqual(C.ring(40, 1), [31, 39, 41, 49])
        self.assertEqual(C.ring(40, 2), [22, 30, 32, 38, 42, 48, 50, 58])   # 4 个正方向 + 4 个斜向
        self.assertEqual(sorted(C.ring(40, 1) + [40]), C.within(40, 1, include_self=True))
        self.assertEqual(C.ring(40, 0), [])

    def test_line_tiles(self):
        self.assertEqual(C.line_tiles(40, C.UP, 3), [31, 22, 13])
        self.assertEqual(C.line_tiles(4, C.UP, 3), [])            # E1 向上越界
        self.assertEqual(C.line_tiles(40, C.RIGHT, 4), [41, 42, 43, 44])
        self.assertEqual(C.line_tiles(76, C.DOWN, 4), [])         # E9 向下越界

    def test_direction_between(self):
        self.assertEqual(C.direction_between(40, 31), C.UP)
        self.assertEqual(C.direction_between(40, 39), C.LEFT)
        self.assertEqual(C.direction_between(40, 41), C.RIGHT)
        self.assertEqual(C.direction_between(40, 49), C.DOWN)
        with self.assertRaises(ValueError):
            C.direction_between(40, 40)

    def test_tile_name(self):
        self.assertEqual(C.tile_name(40), "E5")
        self.assertEqual(C.tile_name(0), "A1")
        self.assertEqual(C.tile_name(76), "E9")

    def test_enemy_of(self):
        self.assertEqual(C.enemy_of(0), 1)
        self.assertEqual(C.enemy_of(1), 0)


class TestEnums(unittest.TestCase):
    def test_action_kind_count(self):
        self.assertEqual(len(ActionKind), 24)   # 规格 21 种 + DRAFT_PICK + DEPLOY + EMERGENCY_WAKE

    def test_phase_names_are_stable(self):
        # 存档与回放依赖这些名字；改名等于破坏存档兼容
        self.assertEqual([p.name for p in Phase], [
            "DRAFT", "DEPLOY", "ROUND_START", "AUGMENT_CHOICE", "ACTION",
            "PENDING_CHOICE", "ROUND_END", "FINISHED"])

    def test_enum_name_roundtrip(self):
        for kind in ActionKind:
            self.assertEqual(enum_from_name(ActionKind, enum_name(kind)), kind)
        self.assertIsNone(enum_name(None))
        self.assertIsNone(enum_from_name(Phase, None))
        with self.assertRaises(KeyError):
            enum_from_name(Phase, "NO_SUCH_PHASE")


if __name__ == "__main__":
    unittest.main()
