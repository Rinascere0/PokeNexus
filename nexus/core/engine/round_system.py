"""轮次流程：轮始与轮末（规则书 §3；设计 04A §3.1、04C §6）。

ROUND_START / ROUND_END 是瞬态阶段：引擎在触发它们的事务提交后自动用独立的事务执行，
直到阶段回到可由玩家行动的状态。

轮始：先手 → AP / EP → 重置每轮计数 → 延迟技能 → 免费抽牌 →（第 2/5/8 轮）强化三选一 → 行动
轮末：异常与场地结算 →（事务收尾里另有控制与全灭重算）→ CP → 全灭 / 到期仪式 / 第 12 轮评分 → 下一轮

护盾、警戒、移动加成、exposed 在**下一次轮始**清零，而不是轮末：两者之间没有任何结算，
效果相同；这样每轮的收尾只做一件事。
"""

from typing import List

from ..enums import Phase, UnitLife
from ..events import Ev
from ..systems import augments, cards, control, endgame, stability
from .context import RuleContext

#: 轮始需要扩展时注册的钩子
ROUND_START_HOOKS = []  # type: List   # 重置与抽牌之后：结算到期的延迟技能（M2）
#: 轮末：按格结算异常与场地（M2）
ROUND_END_TICKS = []    # type: List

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
    for player in state.players:                 # 每轮免费抽 1 张（手满或牌库空则跳过）
        cards.draw_cards(ctx, player.id, rules.hand_round_draw, reason="round_draw")
    ctx.emit(Ev.ROUND_STARTED, round=state.round, priority=state.priority_player,
             ap=rules.ap_of(state.round))
    if state.round in list(rules.augment_rounds):
        augments.open_round_choice(ctx)          # AUGMENT_CHOICE：双方各选一次后回到行动阶段
    else:
        state.phase = Phase.ACTION


def end_round(ctx: RuleContext) -> None:
    state = ctx.state
    for tick in ROUND_END_TICKS:
        tick(ctx)
    stability.settle(ctx)                        # 异常与场地造成的击倒之后重算控制
    control.award_cp(ctx)                        # 每座稳定遗迹为己方 +1 CP
    ctx.emit(Ev.ROUND_ENDED, round=state.round)
    if endgame.round_end_check(ctx):             # 全灭 → 到期仪式 → 第 12 轮评分
        return                                   # 胜负已分：endgame.finish 已把阶段置为 FINISHED
    state.round += 1
    state.phase = Phase.ROUND_START
