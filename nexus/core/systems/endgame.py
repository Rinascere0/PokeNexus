"""终局判定：全灭、到期仪式、第 12 轮评分（规则书 §1.1；设计 04C §5.2–5.3）。

- 全灭在每个事务结束时检查：立即终局，不需要宣言
- 轮末：全灭优先 → 到期仪式 → 第 12 轮仍无胜者则终局评分
- 双方分出高下的规则相同：终局分 → 存活单位数（含休眠）→ 剩余 HP 总和（含休眠）→ 平局
"""

from typing import List, Optional, Tuple

from ..enums import GameResult, Phase, VictoryRoute
from ..events import Ev
from . import victory


def _compare(state, rules) -> Tuple[Optional[int], str]:
    """按 终局分 → 存活单位数 → 剩余 HP 总和 分出胜负。返回 (胜者或 None, 依据)。"""
    players = range(len(state.players))
    vp = [victory.score(state, rules, p)["total"] for p in players]
    if vp[0] != vp[1]:
        return (0 if vp[0] > vp[1] else 1), "VP"
    survivors = [len(victory.living_units(state, p)) for p in players]
    if survivors[0] != survivors[1]:
        return (0 if survivors[0] > survivors[1] else 1), "SURVIVORS"
    hp = [sum(u.hp for u in victory.living_units(state, p)) for p in players]
    if hp[0] != hp[1]:
        return (0 if hp[0] > hp[1] else 1), "HP"
    return None, "DRAW"


def finish(ctx, winner: Optional[int], route: Optional[VictoryRoute], reason: str,
           completed: Optional[List[int]] = None) -> None:
    """写入对局结果并结束对局。``completed`` 是本次完成的宣言所属的玩家。"""
    state = ctx.state
    result = state.result
    result.winner = winner
    if winner is None:
        result.outcome = GameResult.DRAW
    else:
        result.outcome = GameResult.WIN_P0 if winner == 0 else GameResult.WIN_P1
    result.route = route
    result.reason = reason
    result.finished_round = state.round
    result.vp = [victory.score(state, ctx.registry.ruleset, p) for p in range(len(state.players))]
    for player_id in completed or []:
        ctx.emit(Ev.DECLARATION_COMPLETED, player=player_id,
                 route=state.players[player_id].declaration.route.name.lower())
    state.pending_choice = None
    state.phase = Phase.FINISHED
    ctx.emit(Ev.GAME_FINISHED, outcome=result.outcome.name, winner=winner, reason=reason,
             route=route.name.lower() if route is not None else None)


def check_annihilation(ctx) -> bool:
    """对方全部单位被击倒即立即获胜；双方同时全灭为平局。返回对局是否就此结束。"""
    state = ctx.state
    wiped = [victory.annihilated(state, p) for p in range(len(state.players))]
    if not any(wiped):
        return False
    if all(wiped):
        finish(ctx, None, VictoryRoute.ANNIHILATION, "MUTUAL_ANNIHILATION")
    else:
        finish(ctx, wiped.index(False), VictoryRoute.ANNIHILATION, "ANNIHILATION")
    return True


def round_end_check(ctx) -> bool:
    """轮末的胜负检查：全灭 → 到期仪式 → 第 12 轮评分。返回对局是否结束。"""
    state = ctx.state
    rules = ctx.registry.ruleset
    if check_annihilation(ctx):
        return True
    due = [p.id for p in state.players
           if p.declaration is not None and p.declaration.declared_round + 1 == state.round]
    if due:
        # 中途失效的宣言早已被取消，所以"此刻仍然存在"就等于"整轮维持有效"
        if len(due) == 1:
            winner, reason = due[0], "RITUAL"
        else:
            winner, level = _compare(state, rules)
            reason = "RITUAL_" + level
        route = state.players[winner].declaration.route if winner is not None else None
        finish(ctx, winner, route, reason, completed=due)
        return True
    if state.round >= rules.max_rounds:
        winner, level = _compare(state, rules)
        finish(ctx, winner, None, "FINAL_" + level)
        return True
    return False
