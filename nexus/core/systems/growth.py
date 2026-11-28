"""成长：XP/RP 的发放、去重与支援类余量（规则书 §6；设计 04C §1）。

XP 用于进化/专精，RP 用于胜利，二者不互换，不因轮次清零。
只有存活且激活的执行者能获得 XP/RP；去重键在首次触发时即被消耗，不论执行者是否拿得到。
专精与辉石不产生 XP/RP。

对手 RP 的公开下界（裁定 R-15）：只累计对手合法看见的 RP——击倒（施害者已暴露）、
进化（对方已知身份）、遗迹共鸣（占领公开）。
"""

from typing import Optional

from ..enums import ContributionKind
from ..events import Ev
from ..model_game import GameState
from ..model_units import UnitState

#: 取得 XP 之后调用：(ctx, unit, xp, source) -> None（共同成长链接）
XP_HOOKS = []  # type: list


def gain(state: GameState, unit: Optional[UnitState], xp: int = 0, rp: int = 0,
         contribution: Optional[ContributionKind] = None, source: str = "",
         events=None, actor: int = 0, public: Optional[bool] = None) -> bool:
    """给执行者加 XP/RP。返回是否实际发放。``events`` 是 RuleContext（用于发事件）。

    ``public``：对手是否合法看见这次 RP；省略时按"对方是否已知该单位身份"判断。
    """
    if unit is None or not unit.is_active or (xp <= 0 and rp <= 0):
        return False
    unit.xp += xp
    unit.rp += rp
    if contribution is not None:
        unit.add_contribution(contribution)
    if rp > 0 and _opponent_sees(state, unit, public):
        state.players[unit.owner].rp_floor += rp
    if events is not None:
        if xp:
            events.emit(Ev.XP_GAINED, unit_id=unit.id, amount=xp, source=source)
            for hook in XP_HOOKS:
                hook(events, unit, xp, source)
        if rp:
            events.emit(Ev.RP_GAINED, unit_id=unit.id, amount=rp, source=source,
                        kind=contribution.name.lower() if contribution else "")
    return True


def _opponent_sees(state: GameState, unit: UnitState, public: Optional[bool]) -> bool:
    if public is not None:
        return public
    record = state.players[1 - unit.owner].unit_intel.get(unit.id)
    return record is not None and record.species_known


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


def note_relic(ctx, unit: UnitState, tile: int) -> bool:
    """遗迹共鸣：每单位每座遗迹首次 +1 XP / +1 RP（控制类）。返回是否为首次。"""
    state = ctx.state
    player = ctx.player()
    key = "relic:%d:%d" % (unit.id, tile)
    if player.has_xp_key(key):
        return False
    player.add_xp_key(key)
    rewards = ctx.registry.ruleset.rewards
    gain(state, unit, xp=int(rewards["relic_xp"]), rp=int(rewards["relic_rp"]),
         contribution=ContributionKind.CONTROL, source="relic", events=ctx, public=True)
    return True


def note_evolve(ctx, unit: UnitState) -> bool:
    """首次进化（第一次即可，第二段不再给）：+1 RP（成长类）。"""
    state = ctx.state
    player = ctx.player()
    key = "evolve:%d" % unit.id
    if player.has_xp_key(key):
        return False
    player.add_xp_key(key)
    gain(state, unit, rp=int(ctx.registry.ruleset.rewards["first_evolve_rp"]),
         contribution=ContributionKind.GROWTH, source="evolve", events=ctx)
    return True


def note_heal(ctx, source: Optional[UnitState], target: UnitState, gained: int) -> None:
    """累计有效治疗友军 3 HP → +1 RP（支援类），每单位每轮最多一次。只算治疗**另一只**友军的实际回复量。"""
    if gained <= 0 or source is None or source is target or source.owner != target.owner:
        return
    _accumulate(ctx, source, "heal", gained)


def note_intercept(ctx, interceptor: UnitState, hp_loss: int) -> None:
    """累计拦截 3 点 HP 损失 → +1 RP（支援类），每单位每轮最多一次。只算实际 HP 损失，不算护盾吸收。"""
    if hp_loss > 0:
        _accumulate(ctx, interceptor, "intercept", hp_loss)


def _accumulate(ctx, unit: UnitState, kind: str, amount: int) -> None:
    """余量机制：余数跨轮保留；每满阈值（规则集 growth.support_rp_threshold，默认 3）给 1 RP，
    但该单位该类本轮已拿过则丢弃这个阈值。"""
    threshold = int(ctx.registry.ruleset.growth["support_rp_threshold"])
    remainder = "heal_remainder" if kind == "heal" else "intercept_remainder"
    flag = "heal_rp_this_round" if kind == "heal" else "intercept_rp_this_round"
    value = getattr(unit, remainder) + amount
    while value >= threshold:
        value -= threshold
        if not getattr(unit, flag):
            setattr(unit, flag, True)
            gain(ctx.state, unit, rp=1, contribution=ContributionKind.SUPPORT, source=kind, events=ctx)
    setattr(unit, remainder, value)
