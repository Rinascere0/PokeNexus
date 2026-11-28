"""M3 验收（强化流程）：T25 第 2/5/8 轮的三选一与裂隙、T26 共同进退与第六感。
18 个强化各自的效果见 test_m3_augment_effects.py。"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.enums import ContentKind, Phase
from tests.helpers import Harness, duel

E2, E3, D3, E4, F3, G3 = tile_id(4, 1), tile_id(4, 2), tile_id(3, 2), tile_id(4, 3), tile_id(5, 2), tile_id(6, 2)
FAR = tile_id(8, 6)
AROUND = (E2, D3, E4, F3)                       # E3 的四邻


def table(blue="pikachu", ap=10):
    """干净场地：blue 站 E3，敌人远远地站着；双方 AP 给足，轮到蓝方。"""
    h, unit, foe = duel(blue, "squirtle", E3, FAR)
    h.set_ap(0, ap)
    h.set_ap(1, ap)
    return h, unit, foe


def choose(h, player, augment_id, units=(), route="augment"):
    return h.action(player, ActionKind.CHOOSE, route=route,
                    choice_ids=[augment_id] + ["unit:%d" % uid for uid in units])


def reach_choice(h, round_no):
    """把对局推进到第 round_no 轮开始后的强化选择阶段（之后由测试自己提交 CHOOSE）。"""
    h.auto_choices = False
    h.set_round(round_no - 1)
    h.pass_round()
    assert h.state.phase == Phase.AUGMENT_CHOICE and h.state.round == round_no, h.state.phase


class TestT25AugmentChoice(unittest.TestCase):
    def test_round_2_offers_three_distinct_unowned_candidates_from_the_normal_pool(self):
        h, pika, foe = table()
        reach_choice(h, 2)
        choice = h.state.augment
        self.assertEqual(choice.tier, "normal")
        for player in (0, 1):
            mine = choice.candidates[player]
            self.assertEqual((len(mine), len(set(mine))), (3, 3))
            self.assertTrue(set(mine) <= set(h.registry.augment_ids_by_tier["normal"]))
            self.assertEqual(list(h.view(player)["augment"]["candidates"][0]), ["id", "name", "tier", "designate", "desc"])
        legal = h.legal(0)
        self.assertTrue(legal and all(a.kind == ActionKind.CHOOSE and a.route == "augment" for a in legal))
        self.assertTrue(all(a.choice_ids != ["skip"] for a in legal))     # 三选一必须选一个

    def test_choices_are_secret_until_both_have_chosen(self):
        h, pika, foe = table()
        reach_choice(h, 2)
        mine, theirs = h.state.augment.candidates
        picked = next(a for a in mine if a not in theirs)                # 红方候选里没有的一个
        other = theirs[0]
        h.act(choose(h, 0, picked))
        self.assertEqual(h.state.phase, Phase.AUGMENT_CHOICE)             # 双方都选完才结算
        self.assertEqual((h.state.active_player, h.legal(0)), (1, []))    # 蓝方已经选过，不能再选
        self.assertEqual(h.view(0)["augment"]["chosen"], {"id": picked, "units": []})
        self.assertFalse(h.view(0)["augment"]["opponent_chosen"])
        red_view = h.view(1)["augment"]
        self.assertEqual((red_view["chosen"], red_view["opponent_chosen"]), (None, True))
        self.assertNotIn('"%s"' % picked, h.dumps(h.view(1)))             # 对手的视图里没有蓝方选了什么
        self.assertEqual(h.events_of(1, "augment_chosen"), [{"player": 0}])
        self.assertIn("选定了强化", h.texts_of(1)[-1])
        self.assertIn(h.registry.augments[picked].name, h.texts_of(0)[-1])
        self.assertEqual(h.try_act(choose(h, 0, picked)).error_code, "WRONG_PHASE")
        h.act(choose(h, 1, other))
        self.assertEqual((h.state.augment, h.state.phase), (None, Phase.ACTION))
        self.assertEqual((list(h.state.players[0].augments), list(h.state.players[1].augments)), ([picked], [other]))
        self.assertEqual((h.state.active_player, h.state.priority_player), (1, 1))   # 第 2 轮红方先手
        self.assertEqual((h.view(0)["opponent"]["augment_count"], h.view(1)["opponent"]["augment_count"]), (1, 1))
        self.assertNotIn('"%s"' % picked, h.dumps(h.view(1)))             # 结算之后对手仍然只知数量

    def test_only_own_candidates_can_be_chosen(self):
        h, pika, foe = table()
        reach_choice(h, 2)
        mine, theirs = h.state.augment.candidates
        for bad in (next(a for a in theirs if a not in mine), "final_resonance", "skip"):
            self.assertEqual(h.try_act(choose(h, 0, bad)).error_code, "WRONG_CHOICE")
        self.assertEqual(h.try_act(h.action(1, ActionKind.END)).error_code, "WRONG_PHASE")
        self.assertEqual((h.state.players[0].augments, h.state.phase), ([], Phase.AUGMENT_CHOICE))

    def test_rounds_5_and_8_use_the_higher_pools_and_never_repeat_an_owned_augment(self):
        h, pika, foe = table()
        taken = [[], []]
        for round_no, tier in ((2, "normal"), (5, "advanced"), (8, "final")):
            reach_choice(h, round_no)
            self.assertEqual(h.state.augment.tier, tier)
            for player in (0, 1):
                candidates = h.state.augment.candidates[player]
                self.assertTrue(set(candidates) <= set(h.registry.augment_ids_by_tier[tier]))
                self.assertFalse(set(candidates) & set(taken[player]))   # 已拥有的不再出现
            for player in (0, 1):
                taken[player].append(h.state.augment.candidates[player][0])
                h.act(choose(h, player, taken[player][-1]))
            self.assertEqual(h.state.phase, Phase.ACTION)
        self.assertEqual((h.state.players[0].augments, h.state.players[1].augments), (taken[0], taken[1]))
        self.assertEqual((h.state.phase, h.state.round), (Phase.ACTION, 8))

    def test_candidates_depend_only_on_the_seed(self):
        seen = []
        for seed in (77, 77, 78):
            h = Harness(seed).arena()
            reach_choice(h, 2)
            seen.append(h.state.augment.candidates)
        self.assertEqual(seen[0], seen[1])
        self.assertNotEqual(seen[0], seen[2])


class TestRiftAugment(unittest.TestCase):
    def _rift(self, tile=F3):
        h, pika, foe = table()
        h.auto_choices = False
        h.set_content(tile, ContentKind.RIFT)
        return h, pika

    def test_the_first_rift_offers_three_and_must_be_resolved_before_anyone_else_acts(self):
        h, pika = self._rift()
        pool = set(h.registry.augment_ids_by_tier["normal"]) | set(h.registry.augment_ids_by_tier["advanced"])
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        pending = h.state.pending_choice
        candidates = pending.context["candidates"]
        self.assertEqual((pending.kind, pending.decider, pending.context["tile"]), ("rift_augment", 0, F3))
        self.assertEqual((len(candidates), len(set(candidates))), (3, 3))
        self.assertTrue(set(candidates) <= pool)
        self.assertEqual((h.state.phase, h.state.active_player, h.state.tiles[F3].cleared),
                         (Phase.PENDING_CHOICE, 0, True))
        self.assertEqual((h.state.players[0].extra_rift_taken, h.state.players[0].stats.rifts_found, pika.xp),
                         (True, 1, 1))
        self.assertEqual(h.view(0)["pending"], {"kind": "rift_augment", "context": {"tile": F3, "candidates": candidates}})
        self.assertIsNone(h.view(1)["pending"])                          # 候选生成不改变对手视图
        self.assertEqual((h.legal(1), h.events_of(1, "rift_opened")), ([], []))
        names = [c["name"] for c in h.events_of(0, "rift_opened")[0]["candidates"]]
        self.assertEqual(names, [h.registry.augments[a].name for a in candidates])
        self.assertEqual(h.try_act(choose(h, 1, "skip", route="rift")).error_code, "NOT_YOUR_TURN")
        self.assertEqual(h.try_act(h.action(0, ActionKind.DRAW)).error_code, "WRONG_PHASE")
        self.assertIn(("skip",), [tuple(a.choice_ids) for a in h.legal(0)])
        picked = candidates[1]
        h.act(choose(h, 0, picked, route="rift"))
        self.assertEqual((h.state.players[0].augments, h.state.pending_choice, h.state.phase, h.state.active_player),
                         ([picked], None, Phase.ACTION, 1))              # 整个事务结束，行动权才交出去
        h.set_content(D3, ContentKind.RIFT)                               # 之后再探到裂隙：直接得 1 碎片
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=D3))
        self.assertEqual((h.state.players[0].augments, h.state.players[0].fragments, h.state.pending_choice),
                         ([picked], 1, None))

    def test_the_rift_choice_can_be_declined(self):
        h, pika = self._rift()
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        h.act(choose(h, 0, "skip", route="rift"))
        self.assertEqual((h.state.players[0].augments, h.state.phase), ([], Phase.ACTION))
        h.set_content(D3, ContentKind.RIFT)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=D3))   # 机会已经用掉
        self.assertEqual((h.state.players[0].fragments, h.state.players[0].extra_rift_taken), (1, True))

    def test_a_rift_with_no_candidates_left_gives_a_fragment(self):
        h, pika = self._rift()
        for tier in ("normal", "advanced"):
            for augment_id in h.registry.augment_ids_by_tier[tier]:
                h.add_augment(0, augment_id, [pika.id])
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual((h.state.players[0].fragments, h.state.pending_choice, h.state.players[0].extra_rift_taken),
                         (1, None, False))
        self.assertEqual(h.events_of(0, "fragment_gained")[0]["reason"], "rift")

    def test_an_augment_that_needs_a_designation_asks_for_it_with_the_choice(self):
        h, pika = self._rift()
        pool = [a for tier in ("normal", "advanced") for a in h.registry.augment_ids_by_tier[tier]]
        for augment_id in pool:                                           # 只留三个候选，结果确定
            if augment_id not in ("lone_monarch", "energy_reserve", "weather_cycle"):
                h.add_augment(0, augment_id, [pika.id])
        other = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, D3)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual(sorted(h.state.pending_choice.context["candidates"]),
                         ["energy_reserve", "lone_monarch", "weather_cycle"])
        living = [u for u in h.state.units if u.owner == 0 and u.life.name != "DEFEATED"]
        self.assertEqual(sorted(tuple(a.choice_ids) for a in h.legal(0)), sorted(
            [("skip",), ("energy_reserve",), ("weather_cycle",)]      # 孤高王者：每只存活单位一个候选
            + [("lone_monarch", "unit:%d" % u.id) for u in living]))
        self.assertEqual(h.try_act(choose(h, 0, "lone_monarch", route="rift")).error_code, "WRONG_CHOICE")
        h.act(choose(h, 0, "lone_monarch", [other.id], route="rift"))
        self.assertEqual((h.state.players[0].augments[-1], h.state.players[0].augment_targets["lone_monarch"]),
                         ("lone_monarch", [other.id]))


class TestT26MutualSupport(unittest.TestCase):
    def _team(self, ap=6):
        h, pika, foe = table(ap=ap)
        h.add_augment(0, "mutual_support")
        units = [pika] + [h.set_active(h.dormant_of(0).id, tile) for tile in (D3, F3, G3)]
        return h, units

    def guard(self, h, unit):
        return h.act_as(0, h.action(0, ActionKind.GUARD, unit_id=unit.id))

    def test_one_ap_after_three_different_units_have_completed_their_first_action(self):
        h, units = self._team()
        player = h.state.players[0]
        self.guard(h, units[0])
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.GUARD, unit_id=units[0].id))["error_code"],
                         "ALREADY_USED_THIS_ROUND")                      # 同一只单位重复行动不计数
        self.guard(h, units[1])
        self.assertEqual((player.ap, player.extra_ap_used), (4, 0))
        self.guard(h, units[2])                                           # 第 3 只不同单位完成首次主动行动
        self.assertEqual((player.ap, player.extra_ap_used, player.augment_state["mutual_support_done"]), (4, 1, 1))
        self.assertEqual(h.events_of(0, "ap_gained"),
                         [{"player": 0, "amount": 1, "ap": 4, "reason": "mutual_support"}])
        self.assertEqual(h.events_of(1, "ap_gained"), [])
        self.guard(h, units[3])
        self.assertEqual(player.ap, 3)                                    # 每轮只此一次
        h.pass_round()
        self.assertEqual((player.ap, player.extra_ap_used, player.augment_state["mutual_support_done"]), (6, 0, 0))
        for unit in units[:3]:
            self.guard(h, unit)
        self.assertEqual((player.ap, player.extra_ap_used), (4, 1))      # 下一轮重新发放

    def test_the_extra_ap_cap_is_respected(self):
        h, units = self._team()
        player = h.state.players[0]
        player.extra_ap_used = 2                                          # 本轮的额外 AP 已经到上限
        for unit in units[:3]:
            self.guard(h, unit)
        self.assertEqual((player.ap, player.augment_state.get("mutual_support_done", 0)), (3, 0))   # 不发放、也不算用掉
        player.extra_ap_used = 1
        self.guard(h, units[3])
        self.assertEqual((player.ap, player.extra_ap_used), (3, 2))


class TestT26SixthSense(unittest.TestCase):
    def _scout(self, ap=10):
        h, pika, foe = table(ap=ap)
        h.add_augment(0, "sixth_sense")
        for tile in AROUND:
            h.set_content(tile, ContentKind.EMPTY)
        return h, pika

    def test_the_first_scout_of_each_round_is_free_and_still_counts_as_an_action(self):
        h, pika = self._scout()
        player = h.state.players[0]
        scout = h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E2)
        preview = h.preview_as(0, scout)
        self.assertEqual((preview["ap"], preview["is_free"]), (0, True))
        h.act(scout)
        self.assertEqual((player.ap, pika.active_action_count, player.free_action_used), (10, 1, True))
        self.assertEqual((h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=D3))["ap"],
                          h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=D3))["is_free"]),
                         (1, False))                                      # 每轮只有第一次免费
        h.act_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=D3))
        self.assertEqual((player.ap, pika.active_action_count), (9, 2))
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4))["ap"], 2)
        h.pass_round()                                                    # 下一轮重新免费
        self.assertEqual((pika.active_action_count, player.ap, player.free_action_used), (0, 6, False))
        preview = h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4))
        self.assertEqual((preview["ap"], preview["is_free"]), (0, True))
        player.free_action_used = True                                    # 本轮的免费主动行动名额已被占用
        preview = h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4))
        self.assertEqual((preview["ap"], preview["is_free"]), (1, False))

    def test_a_free_scout_overrides_fatigue(self):
        h, pika = self._scout()
        player = h.state.players[0]
        for tile in (E2, D3):                                             # 两次行动之后疲劳生效
            h.act_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=tile))
        self.assertEqual((player.ap, pika.active_action_count), (9, 2))
        player.augment_state["sixth_sense"] = 0                            # 模拟"疲劳已满两次、第六感本轮还没用"
        player.free_action_used = False
        preview = h.preview_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4))
        self.assertEqual((preview["ap"], preview["fatigue_ap"], preview["is_free"]), (0, 1, True))   # 明确免费覆盖疲劳
        h.act_as(0, h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4))
        self.assertEqual((player.ap, pika.active_action_count), (9, 3))


if __name__ == "__main__":
    unittest.main()
