"""M1 验收（行动）：T04 费用与交替、T05 拒绝不改状态、T06 一方结束、T07 地形通行。"""

import unittest
from unittest import mock

from nexus.core.constants import tile_id
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ActionKind, ContentKind, Phase, Terrain
from tests.helpers import Harness

# 约定的坐标。第 3 行全是平地；第 4 行的 D4、F4 是水域，B4、G4 是草丛
E2, C2, D2 = tile_id(4, 1), tile_id(2, 1), tile_id(3, 1)
B3, C3, D3, E3, F3, G3, H3 = (tile_id(1, 2), tile_id(2, 2), tile_id(3, 2), tile_id(4, 2), tile_id(5, 2), tile_id(6, 2), tile_id(7, 2))
E4, D5, E5, D6, E6 = tile_id(4, 3), tile_id(3, 4), tile_id(4, 4), tile_id(3, 5), tile_id(4, 5)

BLUE_TEAM = ["pikachu", "pidgey", "gastly", "squirtle", "snorlax"]
RED_TEAM = ["eevee", "bulbasaur", "riolu", "magikarp", "ralts"]


def arena(seed=1, blue=BLUE_TEAM, red=RED_TEAM):
    return Harness(seed).arena({0: list(blue), 1: list(red)})


def rng_fingerprint(harness):
    return (harness.state.rng.state, harness.state.rng.inc)


def preview_of(h, action):
    return h.engine.preview(action.actor_player, action)


class TestT04Costs(unittest.TestCase):
    def test_T04_move_scout_explore_cost_1_1_2_with_alternation(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E3)
        h.set_content(C3, ContentKind.EMPTY)                 # C3 保持为暗格
        self.assertEqual((h.state.active_player, pika.active_action_count, h.state.players[0].ap), (0, 0, 6))

        move = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3])
        self.assertEqual(preview_of(h, move)["ap"], 1)
        h.act(move)
        self.assertEqual((h.state.players[0].ap, pika.position, h.state.active_player), (5, D3, 1))

        h.act(h.action(1, ActionKind.DRAW))                  # 红方行动一次，轮次交还蓝方
        self.assertEqual(h.state.active_player, 0)

        scout = h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=C3)
        self.assertEqual(preview_of(h, scout)["ap"], 1)
        h.act(scout)
        self.assertEqual((h.state.players[0].ap, h.state.active_player), (4, 1))
        self.assertEqual(h.view(0)["tiles"][C3]["intel"]["level"], "L1")

        h.act(h.action(1, ActionKind.DRAW))
        explore = h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=C3)
        preview = preview_of(h, explore)
        self.assertEqual((preview["ap"], preview["fatigue_ap"]), (2, 1))     # 第三次主动行动：疲劳 +1
        h.act(explore)
        self.assertEqual((h.state.players[0].ap, pika.active_action_count), (2, 3))
        self.assertEqual(h.state.active_player, 1)
        self.assertTrue(h.state.tiles[C3].cleared)

    def test_T04_fatigue_applies_from_the_third_action(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E3)
        h.set_content(E4, ContentKind.EMPTY)
        h.state.players[1].hand = []                  # 红方要连续让出 4 次回合，先清空手牌

        def red_passes():
            h.act(h.action(1, ActionKind.DRAW))
            self.assertEqual(h.state.active_player, 0)

        charge = h.action(0, ActionKind.CHARGE, unit_id=pika.id)
        self.assertEqual((preview_of(h, charge)["ap"], preview_of(h, charge)["fatigue_ap"]), (1, 0))
        h.act(charge)                                          # 第 1 次：蓄力
        red_passes()
        guard = h.action(0, ActionKind.GUARD, unit_id=pika.id)
        self.assertEqual(preview_of(h, guard)["fatigue_ap"], 0)
        h.act(guard)                                           # 第 2 次：警戒
        red_passes()
        scout = h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4)
        self.assertEqual(preview_of(h, scout)["fatigue_ap"], 1)
        h.act(scout)                                           # 第 3 次：疲劳 +1
        red_passes()
        move = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3])
        self.assertEqual(preview_of(h, move)["fatigue_ap"], 1)
        h.act(move)                                            # 第 4 次：仍 +1
        self.assertEqual((h.state.players[0].ap, pika.active_action_count), (0, 4))     # 1+1+2+2 = 6


class TestT05Rejection(unittest.TestCase):
    def test_T05_rejected_actions_leave_state_and_rng_untouched(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E3)
        revision = h.state.revision
        before_hash, before_rng = state_hash(h.state), rng_fingerprint(h)
        h.set_ap(0, 0)
        move = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3])
        self.assertEqual(h.try_act(move).error_code, "NOT_ENOUGH_AP")
        h.set_ap(0, 6)
        stale = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3])
        stale.expected_revision = revision - 1
        self.assertEqual(h.engine.apply(stale).error_code, "STALE_REVISION")
        wrong_actor = h.action(1, ActionKind.DRAW)            # 还没轮到红方
        self.assertEqual(h.try_act(wrong_actor).error_code, "NOT_YOUR_TURN")
        bad_path = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[G3])   # 隔一格跳跃，不相邻
        self.assertEqual(h.try_act(bad_path).error_code, "ILLEGAL_PATH")
        not_adjacent = h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E6)
        self.assertEqual(h.try_act(not_adjacent).error_code, "TARGET_NOT_ADJACENT")
        unknown_unit = h.action(0, ActionKind.CHARGE, unit_id=99)
        self.assertEqual(h.try_act(unknown_unit).error_code, "UNIT_NOT_FOUND")
        # 直接改回 6 AP 后，状态与随机数都和开头完全一样，事务数也没有增加
        self.assertEqual(state_hash(h.state), before_hash)
        self.assertEqual(rng_fingerprint(h), before_rng)
        self.assertEqual(h.state.revision, revision)

    def test_T05_unimplemented_action_rolls_back(self):
        """尚未实现的行动被如实拒绝（NOT_IMPLEMENTED），状态与随机数分毫不动——不会假装成功。
        标准对局的全部行动都已实现，所以这里临时把一种行动从引擎里拿掉来模拟。"""
        from nexus.core.engine import handlers, validator
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E3)
        h.set_content(E4, ContentKind.RIFT)
        before = (state_hash(h.state), rng_fingerprint(h))
        explore = h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E4)
        with mock.patch.object(validator, "ENABLED", validator.ENABLED - {ActionKind.EXPLORE}):
            rejected = h.try_act(explore)                         # 校验器拒绝
            self.assertEqual((rejected.accepted, rejected.error_code), (False, "NOT_IMPLEMENTED"))
            self.assertEqual((state_hash(h.state), rng_fingerprint(h)), before)
            self.assertFalse(h.state.tiles[E4].cleared)
            self.assertFalse(any(a.kind == ActionKind.EXPLORE for a in h.legal(0)))   # 不会出现在合法命令里
        handler = handlers.HANDLERS.pop(ActionKind.EXPLORE)
        try:
            rejected = h.try_act(explore)                         # 校验通过、但没有执行器：执行前被拦下
            self.assertEqual((rejected.accepted, rejected.error_code), (False, "NOT_IMPLEMENTED"))
            self.assertEqual((state_hash(h.state), rng_fingerprint(h)), before)
        finally:
            handlers.HANDLERS[ActionKind.EXPLORE] = handler
        h.act(explore)                                            # 放回去之后同一格就能正常探索
        self.assertTrue(h.state.tiles[E4].cleared)

    def test_T05_finished_game_rejects_everything(self):
        h = arena()
        guard = 0
        while h.state.phase == Phase.ACTION and guard < 40:
            h.act(h.action(h.state.active_player, ActionKind.END))
            guard += 1
        self.assertEqual((h.state.phase, h.state.round), (Phase.FINISHED, 12))
        self.assertEqual(h.try_act(h.action(0, ActionKind.END)).error_code, "WRONG_PHASE")
        self.assertEqual(h.legal(0), [])


class TestT06EndTurn(unittest.TestCase):
    def test_T06_one_side_ends_other_continues(self):
        h = arena()
        self.assertEqual(h.state.active_player, 0)
        h.act(h.action(0, ActionKind.END))                    # 蓝方结束
        self.assertTrue(h.state.players[0].ended)
        self.assertEqual(h.state.active_player, 1)
        self.assertEqual(h.try_act(h.action(0, ActionKind.DRAW)).error_code, "NOT_YOUR_TURN")
        self.assertEqual(len(h.state.players[1].hand), 4)        # 3 张初始 + 第 1 轮轮始抽牌
        red_unit = h.state.deploy.initial_unit_ids[1]
        for _ in range(2):                                     # 红方连续行动，行动权不会回到已结束的蓝方
            h.act(h.action(1, ActionKind.DRAW))
            self.assertEqual(h.state.active_player, 1)
        self.assertEqual(h.try_act(h.action(1, ActionKind.DRAW)).error_code, "HAND_FULL")
        h.act(h.action(1, ActionKind.GUARD, unit_id=red_unit))
        self.assertEqual((h.state.players[1].ap, len(h.state.players[1].hand)), (3, 6))
        h.act(h.action(1, ActionKind.END))
        self.assertEqual((h.state.phase, h.state.round, h.state.active_player), (Phase.ACTION, 2, 1))
        self.assertEqual((h.state.players[0].ended, h.state.players[1].ended), (False, False))
        self.assertEqual([p.ap for p in h.state.players], [6, 6])     # 第 2 轮仍是 6 AP，且不跨轮保存
        self.assertEqual(len(h.state.players[1].hand), 6)        # 轮始免费抽牌因满手跳过
        self.assertEqual(len(h.state.players[0].hand), 5)       # 蓝方拿到轮始免费抽牌


class TestT07Terrain(unittest.TestCase):
    def test_T07_paths_through_water_wall_and_units(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E4)
        squirtle, pidgey, snorlax, gastly = (h.unit(0, name) for name in ("squirtle", "pidgey", "snorlax", "gastly"))
        # 水域：陆地单位不可停留；水行可以
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E5, D5])).error_code,
                         "TILE_NOT_PASSABLE")
        h.set_active(squirtle.id, E5)
        h.act(h.action(0, ActionKind.MOVE, unit_id=squirtle.id, path=[D5]))
        self.assertEqual(squirtle.position, D5)
        h.act(h.action(1, ActionKind.END))                     # 红方结束，蓝方此后可以连续行动
        # 单位阻挡
        h.set_active(snorlax.id, E6)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E5, E6])).error_code,
                         "TILE_OCCUPIED")
        # 岩壁：陆地单位不可通过；飞行可以越过但不能停留
        h.state.tiles[C3].terrain = Terrain.WALL
        h.state.tiles[C3].clear_content()
        h.set_active(pika.id, E3)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[D3, C3])).error_code,
                         "TILE_NOT_PASSABLE")
        h.set_active(pika.id, E2)                              # 把皮卡丘挪开，给波波让位
        h.set_active(pidgey.id, E3)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=pidgey.id, path=[D3, C3])).error_code,
                         "TILE_NOT_PASSABLE")
        h.act(h.action(0, ActionKind.MOVE, unit_id=pidgey.id, path=[D3, C3, B3]))
        self.assertEqual(pidgey.position, B3)                  # 飞行越过岩壁
        # 穿墙：可越过岩壁，但不可停留在岩壁上，也不可进入水域
        h.set_active(gastly.id, C2)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=gastly.id, path=[C3])).error_code,
                         "TILE_NOT_PASSABLE")                  # 不可停留在岩壁上
        h.act(h.action(0, ActionKind.MOVE, unit_id=gastly.id, path=[C3, tile_id(2, 3)]))
        self.assertEqual(gastly.position, tile_id(2, 3))       # 穿墙越过岩壁
        h.set_active(gastly.id, E5)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=gastly.id, path=[D5])).error_code,
                         "TILE_NOT_PASSABLE")                  # 穿墙不可进入水域
        # 移动力上限：皮卡丘 MOV 3，四步非法
        h.set_active(pika.id, H3)
        self.assertEqual(h.try_act(h.action(0, ActionKind.MOVE, unit_id=pika.id,
                                            path=[G3, F3, E3, D3])).error_code, "ILLEGAL_PATH")

    def test_T07_legal_moves_respect_terrain_for_each_movement_type(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E4)
        targets = sorted(a.path[-1] for a in h.legal_of(0, ActionKind.MOVE, pika.id))
        # E4 周围 3 步内的陆地格：第 3 行 5 个、第 2 行 3 个、E1、E5、E6、E7；D4/F4/D5/F5 是水域不可达
        self.assertEqual(targets, sorted([E2, D2, tile_id(5, 1), tile_id(4, 0), C3, D3, E3, F3, G3, E5, E6, tile_id(4, 6)]))
        h.set_active(pika.id, E2)                              # 先把皮卡丘挪走
        pidgey = h.set_active(h.unit(0, "pidgey").id, E4)      # 飞行：同样 3 步，还能落到水域上
        flying = sorted(a.path[-1] for a in h.legal_of(0, ActionKind.MOVE, pidgey.id))
        self.assertIn(D5, flying)
        self.assertIn(tile_id(5, 4), flying)
        self.assertNotIn(tile_id(8, 4), flying)                # I5 距离 4，超出移动力

    def test_T07_move_explore_is_one_action(self):
        h = arena()
        pika = h.set_active(h.unit(0, "pikachu").id, E3)
        h.set_content(G3, ContentKind.EMPTY)
        action = h.action(0, ActionKind.MOVE_EXPLORE, unit_id=pika.id, target_tile=G3, path=[F3])
        preview = preview_of(h, action)
        self.assertEqual((preview["ap"], preview["fatigue_ap"]), (2, 0))
        h.act(action)
        self.assertEqual((h.state.players[0].ap, pika.position, pika.active_action_count), (4, F3, 1))
        self.assertTrue(h.state.tiles[G3].cleared)


if __name__ == "__main__":
    unittest.main()
