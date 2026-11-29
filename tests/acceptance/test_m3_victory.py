"""M3 验收（胜利）：T30 王牌宣言、T31 团队 / 霸权 / 压制、T32 全灭、T33 第 12 轮评分。

宣言之后"事务内任一时刻维持条件失败即取消"，所以下面每种路线都验证：条件达成才能宣言、
维持条件被破坏的瞬间宣言消失、熬过下一整轮即获胜。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.enums import ContributionKind, FieldKind, GameResult, Phase, VictoryRoute
from nexus.core.systems import environment
from tests.helpers import Harness, duel

C5, C6, C7 = tile_id(2, 4), tile_id(2, 5), tile_id(2, 6)
E1 = tile_id(4, 0)
H7 = tile_id(7, 6)
E3, E4, E5, E6, E7, E8, E9 = (tile_id(4, y) for y in (2, 3, 4, 5, 6, 7, 8))
F3, G5, G6, G7 = tile_id(5, 2), tile_id(6, 4), tile_id(6, 5), tile_id(6, 6)
ROW3 = [tile_id(x, 2) for x in range(1, 7)]      # 第 3 行：B3–G3，全是平地
G3 = tile_id(6, 2)
ROW7 = [tile_id(x, 6) for x in range(1, 7)]      # 第 7 行：B7–G7
EXPLORE_AND_BATTLE = int(ContributionKind.EXPLORE) | int(ContributionKind.BATTLE)


def blue(h, action):
    h.set_actor(0)
    return h.act(action)


def red(h, action):
    h.set_actor(1)
    return h.act(action)


def claim(h, unit, player=0):
    return h.action(player, ActionKind.CLAIM, unit_id=unit.id)


def declare(h, route, player=0, unit=None):
    return h.action(player, ActionKind.DECLARE, route=route, unit_id=None if unit is None else unit.id)


def team(h, owner):
    return sorted((u for u in h.state.units if u.owner == owner), key=lambda u: u.id)


def ace_table(round_no=10, red="squirtle", red_tile=tile_id(8, 6)):
    """第 round_no 轮：皮卡丘 RP 8、两类贡献，站在中央遗迹上；双方 AP 6，轮到蓝方。"""
    h, pika, foe = duel("pikachu", red, E5, red_tile)
    pika.rp = 8
    pika.contributions = EXPLORE_AND_BATTLE
    h.set_round(round_no)
    h.set_ap(0, 6)
    h.set_ap(1, 6)
    return h, pika, foe


class TestT30AceDeclaration(unittest.TestCase):
    def test_declared_in_round_10_wins_at_the_end_of_round_11(self):
        h, pika, foe = ace_table()
        self.assertEqual(h.engine.preview(0, declare(h, "ace", unit=pika))["error_code"], "DECLARE_NOT_READY")
        blue(h, claim(h, pika))
        h.set_actor(0)
        command = declare(h, "ace", unit=pika)
        self.assertEqual(h.engine.preview(0, command)["ap"], 1)
        blue(h, command)
        made = h.state.players[0].declaration
        self.assertEqual((made.route, made.declared_round, made.target_unit_id, made.required_tile_id),
                         (VictoryRoute.ACE, 10, pika.id, E5))
        self.assertEqual(h.state.players[0].ap, 4)                          # 6 − 共鸣 1 − 宣言 1
        event = {"player": 0, "route": "ace", "round": 10, "target_unit_id": pika.id, "required_tile_id": E5}
        for player in (0, 1):                                               # 宣言及目标对双方公开
            self.assertEqual(h.events_of(player, "declaration_made"), [event])
        self.assertEqual(h.view(1)["opponent"]["declaration"], {
            "route": "ace", "declared_round": 10, "target_unit_id": pika.id, "required_tile_id": E5})
        self.assertTrue(h.state.players[1].unit_intel[pika.id].species_known)  # 对手知道王牌是谁、在哪
        h.set_actor(0)
        again = declare(h, "ace", unit=pika)
        self.assertEqual(h.engine.preview(0, again)["error_code"], "ALREADY_DECLARED")   # 同时只能有一个
        h.pass_round(2)
        result = h.state.result
        self.assertEqual((h.state.phase, result.outcome, result.winner, result.route, result.reason,
                          result.finished_round),
                         (Phase.FINISHED, GameResult.WIN_P0, 0, VictoryRoute.ACE, "RITUAL", 11))
        self.assertEqual(h.events_of(1, "declaration_completed"), [{"player": 0, "route": "ace"}])
        self.assertEqual((h.legal(0), h.engine.apply(h.action(0, ActionKind.END)).error_code),
                         ([], "WRONG_PHASE"))
        for player in (0, 1):                                               # 对局结束后结果对双方可见，路线也要写对
            self.assertEqual((h.view(player)["result"]["winner"], h.view(player)["result"]["route"]), (0, "ace"))
        # 王牌路线的枚举值是 0：投影里不能把它当成"没有路线"（结算屏靠它写出"路线「王牌觉醒」"）
        self.assertEqual(h.engine.spectator_view()["result"]["route"], "ace")

    def test_moving_off_the_relic_cancels_and_a_new_declaration_can_be_made(self):
        h, pika, foe = ace_table()
        h.set_ap(0, 10)
        blue(h, claim(h, pika))
        blue(h, declare(h, "ace", unit=pika))
        blue(h, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E4]))
        self.assertIsNone(h.state.players[0].declaration)                   # 中途移开即取消
        for player in (0, 1):
            self.assertEqual(h.events_of(player, "declaration_cancelled"), [{"player": 0, "route": "ace"}])
        blue(h, h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[E5]))   # 回到遗迹并重新控制
        blue(h, claim(h, pika))
        blue(h, declare(h, "ace", unit=pika))                               # 可以再次宣言
        self.assertEqual(h.state.players[0].declaration.declared_round, 10)
        h.pass_round(2)
        self.assertEqual((h.state.result.winner, h.state.result.finished_round), (0, 11))

    def test_pushing_the_ace_off_or_contesting_the_relic_cancels(self):
        h, pika, foe = ace_table(red="pidgey", red_tile=E3)
        blue(h, claim(h, pika))
        blue(h, declare(h, "ace", unit=pika))
        red(h, h.action(1, ActionKind.SKILL, unit_id=foe.id, skill_id="gust", target_tile=E5))
        self.assertEqual((h.tile_of(pika.id), h.state.players[0].declaration), (E6, None))   # 被推开
        h, pika, foe = ace_table(red_tile=E7)
        blue(h, claim(h, pika))
        blue(h, declare(h, "ace", unit=pika))
        red(h, h.action(1, ActionKind.MOVE, unit_id=foe.id, path=[E6]))     # 对手让遗迹进入争议
        self.assertIsNone(h.state.players[0].declaration)

    def test_the_window_is_rounds_1_to_11_and_it_completes_at_the_next_round_end(self):
        h, pika, foe = ace_table(round_no=11)
        blue(h, claim(h, pika))
        blue(h, declare(h, "ace", unit=pika))
        h.pass_round()
        self.assertEqual((h.state.phase, h.state.round, h.state.players[0].declaration.declared_round),
                         (Phase.ACTION, 12, 11))                            # 宣言要维持到第 12 轮结束
        h.pass_round()
        self.assertEqual((h.state.result.winner, h.state.result.reason, h.state.result.finished_round),
                         (0, "RITUAL", 12))
        h, pika, foe = ace_table(round_no=12)
        blue(h, claim(h, pika))
        h.set_actor(0)
        self.assertEqual(h.engine.preview(0, declare(h, "ace", unit=pika))["error_code"], "WRONG_ROUND")

    def test_declaration_needs_rp_two_contribution_kinds_and_the_controlled_central_relic(self):
        h, pika, foe = ace_table()
        blue(h, claim(h, pika))
        h.set_actor(0)
        ready = declare(h, "ace", unit=pika)
        self.assertTrue(h.engine.preview(0, ready)["accepted"])
        pika.rp = 7
        self.assertEqual(h.engine.preview(0, ready)["error_code"], "DECLARE_NOT_READY")
        pika.rp = 8
        pika.contributions = int(ContributionKind.BATTLE)                  # 只有一类贡献
        self.assertEqual(h.engine.preview(0, ready)["error_code"], "DECLARE_NOT_READY")
        pika.contributions = EXPLORE_AND_BATTLE
        self.assertEqual(h.engine.preview(0, declare(h, "ace", unit=foe))["error_code"], "ILLEGAL_TARGET")
        self.assertEqual(h.engine.preview(0, declare(h, "nonsense", unit=pika))["error_code"], "ILLEGAL_TARGET")
        self.assertEqual(h.engine.preview(0, declare(h, "resonance"))["error_code"], "DECLARE_NOT_READY")
        h.state.tiles[E5].claim_owner = None                                # 遗迹不再受控
        self.assertEqual(h.engine.preview(0, ready)["error_code"], "DECLARE_NOT_READY")


def resonance_table(rp=(4, 4, 4, 4), relic=True, round_no=3):
    """双方 6 只全部激活。蓝方：前四只在 B3–E3（RP 取自 rp），第 5 只站 C5，第 6 只在 G3。
    红方：前四只在 D7–G7，第 5 只站 G5，第 6 只在 C7（离遗迹 C5 一步）。
    ``relic`` 为真时蓝方已控制 C5。"""
    h = Harness(9).arena()
    for unit, tile in zip(team(h, 0)[:4], ROW3[:4]):
        h.set_active(unit.id, tile)
    for unit, tile in zip(team(h, 1)[:4], ROW7[2:]):
        h.set_active(unit.id, tile)
    for unit, value in zip(team(h, 0), rp):
        unit.rp = value
    h.set_active(team(h, 0)[4].id, C5)
    h.set_active(team(h, 0)[5].id, G3)
    h.set_active(team(h, 1)[4].id, G5)
    h.set_active(team(h, 1)[5].id, C7)
    h.set_ap(0, 6)
    h.set_ap(1, 6)
    h.set_round(round_no)
    if relic:
        blue(h, claim(h, team(h, 0)[4]))
    h.set_actor(0)
    return h


class TestT31OtherRoutes(unittest.TestCase):
    def test_resonance_needs_four_units_at_rp_3_sixteen_total_and_a_relic(self):
        h = resonance_table(rp=(3, 3, 4, 4))                               # 四只达标，但总和 14 + 共鸣的 1 = 15
        self.assertEqual(h.engine.preview(0, declare(h, "resonance"))["error_code"], "DECLARE_NOT_READY")
        h = resonance_table(rp=(4, 4, 4, 2))                               # 总和 14，且只有三只达标
        self.assertEqual(h.engine.preview(0, declare(h, "resonance"))["error_code"], "DECLARE_NOT_READY")
        h = resonance_table(relic=False)
        self.assertEqual(h.engine.preview(0, declare(h, "resonance"))["error_code"], "DECLARE_NOT_READY")
        h = resonance_table()
        blue(h, declare(h, "resonance"))
        self.assertEqual((h.state.players[0].declaration.route, h.state.players[0].ap),
                         (VictoryRoute.RESONANCE, 4))                     # 6 − 共鸣 1 − 宣言 1
        h.pass_round(2)
        self.assertEqual((h.state.result.winner, h.state.result.route), (0, VictoryRoute.RESONANCE))

    def test_resonance_is_cancelled_when_a_unit_dies_or_the_relic_is_contested(self):
        h = resonance_table()
        blue(h, declare(h, "resonance"))
        h.defeat(team(h, 0)[3].id)                                          # 只剩三只 RP ≥ 3
        self.assertIsNone(h.state.players[0].declaration)                   # 击倒的瞬间即取消
        self.assertIsNone(h.view(1)["opponent"]["declaration"])
        h = resonance_table()
        blue(h, declare(h, "resonance"))
        result = red(h, h.action(1, ActionKind.MOVE, unit_id=team(h, 1)[5].id, path=[C6]))   # 敌人走到遗迹旁
        self.assertEqual((h.state.tiles[C5].claim_owner, h.state.players[0].declaration), (None, None))
        kinds = [ev.kind for ev in result.events]
        self.assertLess(kinds.index("claim_lost"), kinds.index("declaration_cancelled"))
        self.assertEqual(h.events_of(0, "declaration_cancelled"), [{"player": 0, "route": "resonance"}])

    def test_hegemony_needs_ten_cp_and_two_relics_and_keeps_needing_both(self):
        h = resonance_table()
        h.set_active(team(h, 1)[4].id, H7)                                  # 把红方那只从 G5 挪开
        h.set_active(team(h, 0)[5].id, G5)
        blue(h, claim(h, team(h, 0)[5]))
        h.set_actor(0)
        h.state.players[0].cp = 9
        self.assertEqual(h.engine.preview(0, declare(h, "hegemony"))["error_code"], "DECLARE_NOT_READY")
        h.state.players[0].cp = 10
        h.state.tiles[G5].claim_owner = None                                # 只控制一座
        self.assertEqual(h.engine.preview(0, declare(h, "hegemony"))["error_code"], "DECLARE_NOT_READY")
        h.state.tiles[G5].claim_owner = 0
        blue(h, declare(h, "hegemony"))
        self.assertEqual(h.state.players[0].declaration.route, VictoryRoute.HEGEMONY)
        red(h, h.action(1, ActionKind.MOVE, unit_id=team(h, 1)[3].id, path=[G6]))   # G7 → G6：G5 进入争议
        self.assertIsNone(h.state.players[0].declaration)
        self.assertEqual(h.events_of(1, "declaration_cancelled"), [{"player": 0, "route": "hegemony"}])

    def test_suppression_needs_four_kills_and_the_enemy_core(self):
        h = resonance_table()
        for unit in team(h, 1)[2:]:
            h.defeat(unit.id)                                               # 对方被击倒 4 只
        core_unit = h.set_active(team(h, 0)[5].id, E9)
        h.set_actor(0)
        self.assertEqual(h.engine.preview(0, declare(h, "suppression"))["error_code"], "DECLARE_NOT_READY")
        blue(h, claim(h, core_unit))
        blue(h, declare(h, "suppression"))
        self.assertEqual(h.state.players[0].declaration.route, VictoryRoute.SUPPRESSION)
        blue(h, h.action(0, ActionKind.MOVE, unit_id=core_unit.id, path=[E8]))
        self.assertIsNone(h.state.players[0].declaration)                   # 离开敌方核心即取消

    def test_both_completing_in_the_same_round_end_are_decided_by_final_score(self):
        h = resonance_table(round_no=5)
        for unit in team(h, 1)[:4]:
            unit.rp = 4                                                     # 红方同样满足团队共鸣
        h.defeat(team(h, 1)[5].id)                                          # 蓝方多一次击倒：终局分更高
        blue(h, declare(h, "resonance"))
        red(h, claim(h, team(h, 1)[4], player=1))
        red(h, declare(h, "resonance", player=1))
        self.assertEqual([p.declaration.route for p in h.state.players],
                         [VictoryRoute.RESONANCE, VictoryRoute.RESONANCE])
        h.pass_round(2)
        # 蓝方：击倒 3 + 遗迹 2 + 四只 RP ≥ 3 共 8；红方：遗迹 2 + 四只 RP ≥ 3 共 8
        self.assertEqual((h.state.result.winner, h.state.result.reason, [v["total"] for v in h.state.result.vp]),
                         (0, "RITUAL_VP", [13, 10]))


class TestT32Annihilation(unittest.TestCase):
    def _last_standing(self, seed=11):
        """双方各剩一只激活单位（皮卡丘 E3、杰尼龟 F3，各 1 HP），其余全部被击倒。"""
        h, pika, foe = duel("pikachu", "squirtle", E3, F3, seed=seed, red_hp=1)
        pika.hp = 1
        for unit in h.state.units:
            if unit not in (pika, foe):
                h.defeat(unit.id)
        return h, pika, foe

    def test_a_dormant_survivor_means_no_annihilation(self):
        h = Harness(11).arena()
        for unit in team(h, 1)[1:]:
            h.defeat(unit.id)                                               # 对方只剩一只休眠的
        h.act(h.action(0, ActionKind.END))
        self.assertEqual((h.state.phase, h.state.result.outcome), (Phase.ACTION, GameResult.ONGOING))

    def test_knocking_out_the_last_enemy_wins_immediately(self):
        h, pika, foe = self._last_standing()
        h.set_ap(0, 6)
        result = blue(h, h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=F3))
        state = h.state.result
        self.assertEqual((h.state.phase, state.outcome, state.winner, state.route, state.reason),
                         (Phase.FINISHED, GameResult.WIN_P0, 0, VictoryRoute.ANNIHILATION, "ANNIHILATION"))
        kinds = [ev.kind for ev in result.events]
        self.assertLess(kinds.index("unit_knocked_out"), kinds.index("game_finished"))   # 同一个事务里立即终局
        self.assertEqual(h.engine.apply(h.action(1, ActionKind.END)).error_code, "WRONG_PHASE")

    def test_both_sides_wiped_out_in_the_same_transaction_is_a_draw(self):
        h, pika, foe = self._last_standing()
        for unit in (pika, foe):                                            # 最后两只站在火焰里，轮末同时倒下
            environment.set_field(h.context(), unit.position, FieldKind.FIRE)
        h.pass_round()
        state = h.state.result
        self.assertEqual((h.state.phase, state.outcome, state.winner, state.reason),
                         (Phase.FINISHED, GameResult.DRAW, None, "MUTUAL_ANNIHILATION"))


class TestT33FinalScore(unittest.TestCase):
    def _final_round(self):
        h = Harness(7).arena()
        h.set_round(12)
        h.set_ap(0, 6)
        return h

    def _red_three_points(self, h):
        """红方的终局分凑成 3：一座稳定控制的遗迹（2）+ 一只找到的区域伙伴（1）。"""
        theirs = team(h, 1)
        h.set_active(theirs[4].id, C5)
        h.state.tiles[C5].claim_owner = 1
        h.state.players[1].found_partners = [u.id for u in theirs if u.partner_kind.name == "REGIONAL"][:1]

    def test_final_score_counts_every_line_for_both_sides(self):
        """红方视角的同一张评分表：击倒、遗迹、RP ≥ 3、找到伙伴、王牌加成、敌方核心。"""
        h = self._final_round()
        mine, theirs = team(h, 0), team(h, 1)
        h.defeat(mine[0].id)                                                # 红方击倒一名敌人 3
        for index, value in enumerate((8, 3)):
            h.set_active(theirs[index].id, ROW7[2 + index])
            theirs[index].rp = value                                        # 两只 RP ≥ 3 各 2；RP 8 额外 3
        h.set_active(theirs[4].id, G5)
        theirs[4].hp = 1
        h.set_active(theirs[5].id, E1)
        theirs[5].hp = 1
        h.state.tiles[G5].claim_owner = 1                                   # 一座遗迹 2
        h.state.tiles[E1].claim_owner = 1                                   # 敌方（蓝方）核心 3
        h.state.players[1].found_partners = [u.id for u in theirs
                                             if u.partner_kind.name in ("REGIONAL", "CENTRAL")]
        h.pass_round()
        blue_zero = {"ko": 0, "relic": 0, "unit_rp3": 0, "partner_found": 0, "ace_bonus": 0, "enemy_core": 0,
                     "total": 0}
        red = {"ko": 3, "relic": 2, "unit_rp3": 4, "partner_found": 4, "ace_bonus": 3, "enemy_core": 3, "total": 19}
        self.assertEqual((h.state.result.winner, h.state.result.reason, h.state.result.vp), (1, "FINAL_VP", [blue_zero, red]))

    def test_round_12_without_a_winner_is_decided_by_final_score(self):
        h = self._final_round()
        mine, theirs = team(h, 0), team(h, 1)
        for unit in theirs[4:]:
            h.defeat(unit.id)                                               # 每击倒一名敌人 3
        for index, value in enumerate((8, 3, 3, 1)):
            h.set_active(mine[index].id, ROW3[index])
            mine[index].rp = value                                          # RP ≥ 3 的三只各 2；任一 RP ≥ 8 额外 3
        h.set_active(mine[4].id, C5)
        h.set_active(mine[5].id, E9)                                        # 敌方核心
        blue(h, claim(h, mine[4]))                                          # 每座稳定遗迹 2
        blue(h, claim(h, mine[5]))                                          # 控制敌方核心 3
        h.state.players[0].found_partners = [u.id for u in mine
                                             if u.partner_kind.name in ("REGIONAL", "CENTRAL")]   # 4 只 × 1
        h.pass_round()
        state = h.state.result
        expected = {"ko": 6, "relic": 2, "unit_rp3": 6, "partner_found": 4, "ace_bonus": 3, "enemy_core": 3,
                    "total": 24}
        zero = {"ko": 0, "relic": 0, "unit_rp3": 0, "partner_found": 0, "ace_bonus": 0, "enemy_core": 0,
                "total": 0}
        self.assertEqual((h.state.phase, state.outcome, state.winner, state.route, state.reason,
                          state.finished_round, state.vp),
                         (Phase.FINISHED, GameResult.WIN_P0, 0, None, "FINAL_VP", 12, [expected, zero]))
        self.assertEqual(h.events_of(1, "game_finished"),
                         [{"outcome": "WIN_P0", "winner": 0, "reason": "FINAL_VP", "route": None}])

    def test_ties_go_to_survivors_then_total_hp_then_a_draw(self):
        def tied_score(h):                                                  # 蓝方一次击倒 3 分 = 红方 3 分
            h.defeat(team(h, 1)[0].id)
            self._red_three_points(h)
        h = self._final_round()                                             # 存活单位数：蓝 6、红 5
        tied_score(h)
        h.pass_round()
        self.assertEqual((h.state.result.winner, h.state.result.reason), (0, "FINAL_SURVIVORS"))
        h = self._final_round()                                             # 存活数相同（5 = 5）、各一次击倒（3 = 3）：比剩余 HP 总和
        h.defeat(team(h, 1)[0].id)
        h.defeat(team(h, 0)[0].id)
        for unit in team(h, 1):
            if not unit.is_defeated:
                unit.hp = 1                                                 # 含休眠单位
        h.pass_round()
        self.assertEqual((h.state.result.winner, h.state.result.reason), (0, "FINAL_HP"))
        h = self._final_round()                                             # 终局分、存活数、剩余 HP 全部相同：平局
        for unit in h.state.units:
            unit.hp = 1
        h.pass_round()
        self.assertEqual((h.state.result.winner, h.state.result.outcome, h.state.result.reason),
                         (None, GameResult.DRAW, "FINAL_DRAW"))


if __name__ == "__main__":
    unittest.main()
