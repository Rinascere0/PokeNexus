"""行动执行器（M3）：CHOOSE——强化三选一、裂隙强化、战斗惯性的免费移动。

- 强化选择（AUGMENT_CHOICE）：登记一名玩家的秘密选择；双方都选完后应用并回到行动阶段
- 待选择（PENDING_CHOICE）：只有决策者能提交；结算后回到行动阶段，行动权才交给对方
"""

from ..enums import ActionKind, Phase
from ..events import Ev
from ..systems import augments, stability
from .context import RuleContext
from .handlers import MOVE_HOOKS, place_unit, register

RIFT = "rift"
AUGMENT = "augment"
MOMENTUM = "momentum"
SKIP = "skip"
UNIT_PREFIX = "unit:"


def _unit_ids(refs) -> list:
    return [int(ref[len(UNIT_PREFIX):]) for ref in refs]


def _resolve_augment(ctx: RuleContext, action) -> None:
    augment_id = action.choice_ids[0]
    if ctx.state.pending_choice is not None:                 # 裂隙：选 1 个或放弃
        ctx.state.pending_choice = None
        ctx.state.phase = Phase.ACTION
        if augment_id == SKIP:
            return
        augments.apply_chosen(ctx, ctx.actor, augment_id, _unit_ids(action.choice_ids[1:]))
    else:
        augments.record_choice(ctx, ctx.actor, augment_id, _unit_ids(action.choice_ids[1:]))


def _resolve_momentum(ctx: RuleContext, action) -> None:
    """战斗惯性的免费移动：不计疲劳、不发 AP、不触发移动奖励；仍会触发警戒与火焰。"""
    state = ctx.state
    unit = state.units[state.pending_choice.context["unit_id"]]  # type: ignore[union-attr]
    state.pending_choice = None
    state.phase = Phase.ACTION
    tile_text = action.choice_ids[0]
    if tile_text == SKIP or not unit.is_active:
        return
    tile = int(tile_text)
    place_unit(state, unit, tile)
    stability.settle(ctx)
    ctx.source_unit_id = unit.id
    for hook in MOVE_HOOKS:
        if hook(ctx, unit, tile) or unit.is_defeated:
            break
    if unit.is_active:
        ctx.emit(Ev.MOVED, unit_id=unit.id, path=[tile], destination=unit.position, reason="battle_momentum")


@register(ActionKind.CHOOSE)
def _choose(ctx: RuleContext, action, _v) -> None:
    if action.route == MOMENTUM:
        _resolve_momentum(ctx, action)
    else:
        _resolve_augment(ctx, action)
