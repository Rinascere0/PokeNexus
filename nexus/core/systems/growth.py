"""成长（M1 部分）：XP/RP 的发放与去重。

XP 用于进化/专精，RP 用于胜利，二者不互换。所有来源带去重键（存于 PlayerState.xp_keys）。
只有存活且激活的执行者能获得 XP/RP；去重键在首次触发时即被消耗，不论执行者是否拿得到。

进化、辉石、专精、学习机在 M3 补充到本模块。
"""

from typing import Optional

from ..enums import ContributionKind
from ..events import Ev
from ..model_game import GameState, PlayerState
from ..model_units import UnitState


def gain(state: GameState, unit: Optional[UnitState], xp: int = 0, rp: int = 0,
         contribution: Optional[ContributionKind] = None, source: str = "",
         events=None, actor: int = 0) -> bool:
    """给执行者加 XP/RP。返回是否实际发放。``events`` 是 RuleContext（用于发事件）。"""
    if unit is None or not unit.is_active or (xp <= 0 and rp <= 0):
        return False
    unit.xp += xp
    unit.rp += rp
    if contribution is not None:
        unit.add_contribution(contribution)
    if events is not None:
        if xp:
            events.emit(Ev.XP_GAINED, unit_id=unit.id, amount=xp, source=source)
        if rp:
            events.emit(Ev.RP_GAINED, unit_id=unit.id, amount=rp, source=source,
                        kind=contribution.name.lower() if contribution else "")
    return True


def note_partner_found(ctx, executor: Optional[UnitState], partner: UnitState) -> bool:
    """首次找到己方非初始伙伴：执行者 +1 XP / +1 RP（探索类）。返回是否为首次。"""
    state = ctx.state
    player = state.players[partner.owner]
    key = "partner:%d" % partner.id
    if key in player.xp_keys:
        return False
    player.add_xp_key(key)
    if partner.id not in player.found_partners:
        player.found_partners.append(partner.id)
    rules = ctx.registry.ruleset.rewards
    gain(state, executor, xp=int(rules["find_partner_xp"]), rp=int(rules["find_partner_rp"]),
         contribution=ContributionKind.EXPLORE, source="partner", events=ctx, actor=partner.owner)
    return True


def note_resource(ctx, executor: Optional[UnitState], tile: int) -> None:
    """首次获得某格资源（道具、碎片、裂隙）：执行者 +1 XP；每单位每轮最多一次。"""
    state = ctx.state
    player = ctx.player()
    key = "tile:%d" % tile
    if key in player.xp_keys:
        return
    player.add_xp_key(key)
    if executor is None or not executor.is_active or executor.resource_xp_this_round:
        return
    executor.resource_xp_this_round = True
    gain(state, executor, xp=int(ctx.registry.ruleset.rewards["resource_xp"]),
         source="resource", events=ctx, actor=player.id)
