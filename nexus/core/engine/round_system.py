"""轮次流程：轮始与轮末（规则书 §3；设计 04A §3.1、04C §6）。

ROUND_START / ROUND_END 是瞬态阶段：引擎在触发它们的事务提交后自动用独立的事务执行，
直到阶段回到可由玩家行动的状态。
"""

from typing import List

from ..enums import GameResult, Phase, UnitLife
from ..events import Ev
from .context import RuleContext

#: 轮始/轮末需要扩展时注册的钩子（状态结算、延迟技能、强化选择、控制与胜利在 M2/M3 注册）
ROUND_START_HOOKS = []  # type: List
ROUND_END_TICKS = []    # type: List   # 轮末：按格结算异常与场地（M2）
ROUND_END_CHECKS = []   # type: List   # 轮末：控制、CP、宣言、胜负（M3）

#: 每轮重置为 0 的计数
_RESET_COUNTERS = ("active_action_count", "damage_action_count")
#: 每轮重置为 False 的标记（注意必须用 False 而不是 0：否则存档往返后 JSON 文本会变，哈希对不上）
_RESET_FLAGS = ("reaction_used", "fire_hit_this_round", "preemptible_hit_done", "hold_ground_used",
                "resource_xp_this_round", "heal_rp_this_round", "intercept_rp_this_round",
                "vigilance", "exposed")


def start_round(ctx: RuleContext) -> None:
    state = ctx.state
    rules = ctx.registry.ruleset
    state.priority_player = (state.round - 1) % len(state.players)
    state.active_player = state.priority_player
    for player in state.players:
        player.ap = rules.ap_of(state.round)
        player.extra_ap_used = 0
        player.ended = False
        player.free_action_used = False
        player.discard_used = False
        player.stats.ai_commands_this_round = 0
        for key in list(player.augment_state):
            if key != "void_within":            # 空无之中是跨轮累计，其余都是"每轮首次"
                player.augment_state[key] = 0
    for unit in state.units:
        if unit.life != UnitLife.ACTIVE:
            continue
        if state.round > 1:
            unit.ep = min(unit.max_ep, unit.ep + rules.ep_recovery)
        for name in _RESET_COUNTERS:
            setattr(unit, name, 0)
        for name in _RESET_FLAGS:
            setattr(unit, name, False)
        unit.shield = 0
        unit.movement_bonus = 0
    for hook in ROUND_START_HOOKS:
        hook(ctx)
    from ..systems import cards
    for player in state.players:                 # 每轮免费抽 1 张（手满或牌库空则跳过）
        cards.draw_cards(ctx, player.id, rules.hand_round_draw, reason="round_draw")
    ctx.emit(Ev.ROUND_STARTED, round=state.round, priority=state.priority_player,
             ap=rules.ap_of(state.round))
    state.phase = Phase.ACTION


def end_round(ctx: RuleContext) -> None:
    state = ctx.state
    rules = ctx.registry.ruleset
    for tick in ROUND_END_TICKS:
        tick(ctx)
    ctx.emit(Ev.ROUND_ENDED, round=state.round)
    finished = False
    for check in ROUND_END_CHECKS:
        finished = check(ctx) or finished
    if not finished and state.round >= rules.max_rounds:
        # 临时收尾：第 12 轮结束必须停止对局。真正的终局 VP 评分在 M3 的 victory 钩子里实现，
        # 那之后本分支不会再被走到（这里的 DRAW 不代表规则结果）。
        state.result.outcome = GameResult.DRAW
        state.result.reason = "MAX_ROUNDS_UNSCORED"
        finished = True
    if finished or state.result.outcome != GameResult.ONGOING:
        state.phase = Phase.FINISHED
        if state.result.finished_round == 0:
            state.result.finished_round = state.round
        ctx.emit(Ev.GAME_FINISHED, outcome=state.result.outcome.name,
                 winner=state.result.winner, route=state.result.route.name if state.result.route else None)
        return
    state.round += 1
    state.phase = Phase.ROUND_START
