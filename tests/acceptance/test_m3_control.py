"""M3 验收（控制与紧急唤醒）：T29 遗迹占领及争议、T38 紧急唤醒。

遗迹 C5 / E5 / G5 = 格 38 / 40 / 42；核心 E1（蓝）= 格 4，E9（红）= 格 76。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.engine.costs import compute_cost
from nexus.core.engine.serialization import clone
from tests.helpers import Harness, duel

E1, E3, E4, E5, E6, E7 = (tile_id(4, y) for y in (0, 2, 3, 4, 5, 6))
G5, G6, I7 = tile_id(6, 4), tile_id(6, 5), tile_id(8, 6)
FAR = I7


def relic_duel(blue="pikachu", red="squirtle", red_tile=FAR, seed=3):
    """皮卡丘站在中央遗迹 E5；敌人按需要摆放。双方 AP 给足，轮到蓝方。"""
    h, pika, foe = duel(blue, red, E5, red_tile, seed=seed)
    h.set_ap(0, 6)
    h.set_ap(1, 6)
    return h, pika, foe


def blue(h, action):
    """让蓝方连续行动（交接行动权，不消耗 AP），执行并断言被接受。"""
    h.set_actor(0)
    return h.act(action)


def claim(h, unit):
    return h.action(0, ActionKind.CLAIM, unit_id=unit.id)


class TestT29Claim(unittest.TestCase):
    def test_claim_sets_control_and_gives_the_contribution_once(self):
        h, pika, foe = relic_duel()
        self.assertEqual(h.engine.preview(0, claim(h, pika))["ap"], 1)
        blue(h, claim(h, pika))
        self.assertEqual((h.state.tiles[E5].claim_owner, h.state.players[0].ap), (0, 5))
        self.assertEqual((pika.xp, pika.rp), (1, 1))                       # 遗迹共鸣：+1 XP / +1 RP
        self.assertIn("control", next(u for u in h.view(0)["own_units"] if u["id"] == pika.id)["contributions"])
        self.assertEqual((pika.relic_contributions, h.state.players[0].rp_floor), ([E5], 1))   # 占领公开
        for player in (0, 1):
            self.assertEqual(h.events_of(player, "claim_set"), [{"tile": E5, "player": 0, "unit_id": pika.id}])
        self.assertEqual(h.events_of(1, "xp_gained") + h.events_of(1, "rp_gained"), [])   # 成长是私密的
        # 控制仍在、该单位在此的贡献也领过了：没有可执行的共鸣
        h.set_actor(0)
        again = claim(h, pika)
        self.assertEqual((h.engine.preview(0, again)["error_code"], h.state.players[0].ap), ("NO_VALID_TARGET", 5))

    def test_leaving_drops_control_at_once_and_it_does_not_come_back_by_itself(self):
        h, pika, foe = relic_duel()
        blue(h, claim(h, pika))
        blue(h, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E4]))
        self.assertIsNone(h.state.tiles[E5].claim_owner)                   # 离开即失去
        self.assertEqual(h.events_of(1, "claim_lost"), [{"tile": E5, "player": 0}])
        blue(h, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E5]))
        self.assertIsNone(h.state.tiles[E5].claim_owner)                   # 回来也不会自动恢复
        blue(h, claim(h, pika))
        self.assertEqual((h.state.tiles[E5].claim_owner, pika.xp, pika.rp), (0, 1, 1))   # 再共鸣，不重复刷分

    def test_enemy_adjacent_drops_control_at_once_and_a_visible_one_blocks_the_claim(self):
        h, pika, foe = relic_duel(red_tile=E7)
        blue(h, claim(h, pika))
        h.set_actor(1)
        h.act(h.action(1, ActionKind.MOVE, unit_id=foe.id, path=[E6]))     # 走到遗迹旁
        self.assertIsNone(h.state.tiles[E5].claim_owner)                   # 立即进入争议
        h.set_actor(0)
        contested = claim(h, pika)
        self.assertEqual((h.engine.preview(0, contested)["error_code"], h.state.players[0].ap),
                         ("RELIC_CONTESTED", 5))                           # 拒绝不扣费
        h.set_actor(1)
        h.act(h.action(1, ActionKind.MOVE, unit_id=foe.id, path=[E7]))     # 争议解除
        self.assertIsNone(h.state.tiles[E5].claim_owner)                   # 仍需重新执行共鸣
        blue(h, claim(h, pika))
        self.assertEqual(h.state.tiles[E5].claim_owner, 0)

    def test_only_enemy_units_next_to_the_relic_matter(self):
        """规则书 §10：争议只看相邻的激活**敌人**。己方单位站在遗迹旁不妨碍共鸣，也不会让已有的控制失效。"""
        h, pika, foe = relic_duel()
        mate = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, E3)
        blue(h, h.action(0, ActionKind.MOVE, unit_id=mate.id, path=[E4]))     # 走到遗迹旁边，此时还没有控制
        self.assertTrue(h.preview_as(0, claim(h, pika))["accepted"])          # 己方单位在旁：不算争议
        blue(h, claim(h, pika))
        self.assertEqual(h.state.tiles[E5].claim_owner, 0)
        blue(h, h.action(0, ActionKind.MOVE, unit_id=mate.id, path=[E3]))     # 离开又回来
        blue(h, h.action(0, ActionKind.MOVE, unit_id=mate.id, path=[E4]))
        self.assertEqual((h.state.tiles[E5].claim_owner, h.events_of(0, "claim_lost")), (0, []))
        h.pass_round()
        self.assertEqual(h.state.players[0].cp, 1)                            # 轮末仍然算稳定控制

    def test_hidden_adjacent_enemy_claim_is_accepted_then_fails_without_refund(self):
        """裁定 R-11：只有隐藏的激活敌人相邻时，命令被接受、结算失败、AP 不退，公开"争议"但不指明是谁。"""
        h, pika, foe = relic_duel()
        unseen = (h.dumps(h.view(0)), [a.to_dict() for a in h.legal(0)])
        h.set_active(foe.id, E6)                                           # 挪到遗迹旁；蓝方的视野记录未变 = 它看不见
        self.assertEqual((h.dumps(h.view(0)), [a.to_dict() for a in h.legal(0)]), unseen)   # 眼前的一切分不出有无
        self.assertIsNone(h.view(0)["tiles"][E6]["occupant"])
        self.assertEqual(h.engine.preview(0, claim(h, pika))["accepted"], True)
        blue(h, claim(h, pika))
        self.assertIsNone(h.state.tiles[E5].claim_owner)
        self.assertEqual((h.state.players[0].ap, pika.xp, pika.rp), (5, 0, 0))
        for player in (0, 1):
            self.assertEqual(h.events_of(player, "claim_failed"), [{"tile": E5, "player": 0}])

    def test_being_pushed_off_drops_control(self):
        h, pika, foe = relic_duel(red="pidgey", red_tile=E3)
        blue(h, claim(h, pika))
        h.set_actor(1)
        h.act(h.action(1, ActionKind.SKILL, unit_id=foe.id, skill_id="gust", target_tile=E5))
        self.assertEqual((h.tile_of(pika.id), h.state.tiles[E5].claim_owner), (E6, None))
        kinds = h.kinds_of(0)
        self.assertLess(kinds.index("pushed"), kinds.index("claim_lost"))  # 推动立即更新控制

    def test_core_can_be_claimed_but_gives_nothing(self):
        h, pika, foe = relic_duel()
        snorlax = h.set_active(h.morph(h.dormant_of(0).id, "snorlax").id, E1)
        blue(h, claim(h, snorlax))
        self.assertEqual((h.state.tiles[E1].claim_owner, snorlax.xp, snorlax.rp), (0, 0, 0))
        self.assertEqual(h.events_of(0, "claim_set"), [{"tile": E1, "player": 0, "unit_id": snorlax.id}])

    def test_cp_accumulates_at_round_end_for_each_stable_relic_only(self):
        h, pika, foe = relic_duel()
        second = h.set_active(h.morph(h.dormant_of(0).id, "pidgey").id, G5)
        blue(h, claim(h, pika))
        blue(h, claim(h, second))
        self.assertEqual(h.state.players[0].cp, 0)                         # 只在轮末累计
        h.pass_round()
        self.assertEqual((h.state.players[0].cp, h.state.players[1].cp), (2, 0))
        self.assertEqual(h.events_of(1, "cp_gained"),
                         [{"player": 0, "tile": E5, "amount": 1, "cp": 1},
                          {"player": 0, "tile": G5, "amount": 1, "cp": 2}])
        h.set_active(foe.id, G6)                                           # 敌人站到 G5 旁：G5 进入争议
        h.pass_round()
        self.assertEqual((h.state.players[0].cp, h.state.tiles[G5].claim_owner), (3, None))
        self.assertEqual(h.events_of(1, "cp_gained"), [{"player": 0, "tile": E5, "amount": 1, "cp": 3}])


class TestT38EmergencyWake(unittest.TestCase):
    def _no_active_units(self, seed=5):
        h = Harness(seed).arena()
        h.set_dormant(h.state.deploy.initial_unit_ids[0], tile_id(0, 1))   # 唯一的激活单位也回到休眠
        h.set_ap(0, 6)
        return h

    def test_legal_only_with_no_active_unit_and_a_dormant_partner(self):
        h = Harness(5).arena()
        self.assertFalse(any(a.kind == ActionKind.EMERGENCY_WAKE for a in h.legal(0)))
        self.assertEqual(h.try_act(h.action(0, ActionKind.EMERGENCY_WAKE)).error_code, "NO_VALID_TARGET")
        h = self._no_active_units()
        h.first_legal(0, ActionKind.EMERGENCY_WAKE)                        # 没有激活单位不是全灭：对局继续
        cost = compute_cost(h.view(0), h.registry, ActionKind.EMERGENCY_WAKE)
        self.assertEqual((cost.ap, cost.counts_fatigue), (2, False))       # 2 AP，不归属单位、不计疲劳

    def test_wakes_a_random_dormant_unit_publicly_and_only_once(self):
        h = self._no_active_units()
        dormant = sorted((u for u in h.state.units if u.owner == 0 and u.is_dormant), key=lambda u: u.id)
        expected = dormant[clone(h.state.rng).bounded(len(dormant))]       # 裁定 R-04：游戏 RNG，按 ID 排序后均匀抽
        before = h.state.rng.state
        h.act(h.action(0, ActionKind.EMERGENCY_WAKE))
        self.assertNotEqual(h.state.rng.state, before)
        self.assertEqual([u.id for u in h.state.units if u.owner == 0 and u.is_active], [expected.id])
        self.assertEqual((expected.ep, h.state.tiles[expected.position].occupant_id), (2, expected.id))
        self.assertEqual((h.state.players[0].ap, h.state.players[0].emergency_wake_used), (4, True))
        event = {"player": 0, "unit_id": expected.id, "tile": expected.position}
        for player in (0, 1):                                              # 位置与身份对双方公开
            self.assertEqual(h.events_of(player, "emergency_awaken"), [event])
            self.assertIn("紧急唤醒", h.texts_of(player)[0])
        seen = next(e for e in h.view(1)["enemy_units"] if e["unit_id"] == expected.id)
        self.assertEqual((seen["species_known"], seen["last_position"]), (True, expected.position))
        h.set_actor(0)
        self.assertEqual(h.try_act(h.action(0, ActionKind.EMERGENCY_WAKE)).error_code, "ALREADY_USED")

    def test_needs_two_ap(self):
        h = self._no_active_units()
        h.set_ap(0, 1)
        self.assertEqual(h.try_act(h.action(0, ActionKind.EMERGENCY_WAKE)).error_code, "NOT_ENOUGH_AP")


if __name__ == "__main__":
    unittest.main()
