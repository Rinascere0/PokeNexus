"""反应：拦截、反击、警戒（规则书 §5、§8；设计 04B §1.2、§1.6）。

反应次数（反击 / 拦截 / 警戒）每单位每轮共用一次，都不计疲劳、不计伤害行动次数。
反击与警戒触发的攻击都是"一般属性、威力 −1"的直接攻击，不再引发新的反应。
"""

from typing import List, Optional

from ..constants import manhattan, neighbors
from ..enums import ElementType, SkillShape, StatusKind
from ..events import Ev
from ..model_units import UnitState
from . import damage
from .targeting import Hit

#: 反击后钩子（M3 的攻守转换、攻守相济注册）：(ctx, counter_user, target) → None
COUNTER_HOOKS = []     # type: List
#: 拦截后钩子（M3 的攻守相济注册）：(ctx, interceptor, original) → None
INTERCEPT_HOOKS = []   # type: List


def can_react(ctx, unit: UnitState, ep_cost: int) -> bool:
    return (unit.is_active and not unit.has_status(StatusKind.SLEEP)
            and not unit.reaction_used and unit.ep >= ep_cost)


def _spend_reaction(ctx, unit: UnitState, ep_cost: int) -> None:
    unit.ep -= ep_cost
    unit.reaction_used = True


def apply_intercepts(ctx, attacker: UnitState, hits: List[Hit], skill) -> List[Hit]:
    """直线技能：受击的激活单位旁若有可拦截的友军，由后者承受这一发。返回新的命中列表。"""
    if skill.shape != SkillShape.LINE:
        return hits
    state = ctx.state
    rules = ctx.registry.ruleset
    struck_ids = set(hit.unit_id for hit in hits if hit.unit_id is not None)
    result = []  # type: List[Hit]
    for hit in hits:
        target = state.units[hit.unit_id] if hit.unit_id is not None else None
        interceptor = None  # type: Optional[UnitState]
        if target is not None and target.is_active and state.intercept_enabled[target.owner]:
            for tile in sorted(neighbors(hit.tile)):
                other = state.unit_at(tile)
                if (other is None or other.owner != target.owner or other.id in struck_ids
                        or other.arm < rules.intercept_min_arm or not can_react(ctx, other, rules.intercept_ep)):
                    continue
                interceptor = other
                break                       # 格 ID 最小者
        if interceptor is None:
            result.append(hit)
            continue
        _spend_reaction(ctx, interceptor, rules.intercept_ep)
        state.players[interceptor.owner].stats.intercepts += 1
        ctx.emit(Ev.INTERCEPTED, interceptor=interceptor.id, original=target.id if target else None,
                 tile=hit.tile)
        for hook in INTERCEPT_HOOKS:
            hook(ctx, interceptor, target)
        result.append(Hit(tile=interceptor.position, unit_id=interceptor.id,
                          content_kind=hit.content_kind, intercepted=True))
    return result


def _reaction_strike(ctx, actor: UnitState, target: UnitState, name: str, cause: str) -> None:
    rules = ctx.registry.ruleset
    ctx.is_reaction = True
    ctx.source_unit_id = actor.id
    damage.strike(ctx, actor, target, damage.AttackSpec(
        ElementType.NORMAL, rules.counter_power, name, is_skill=False, cause=cause))
    ctx.is_reaction = False


def resolve_counters(ctx, attacker: UnitState, struck: List[UnitState], skip, no_counter: bool) -> int:
    """全部直接命中之后，按格 ID 顺序处理受击者的普通反击。返回发生的反击次数。"""
    if no_counter or not attacker.is_active:
        return 0
    state = ctx.state
    rules = ctx.registry.ruleset
    count = 0
    ordered = sorted((u for u in struck if u.position is not None), key=lambda u: u.position)  # type: ignore[arg-type,return-value]
    for target in ordered:
        if (target.id in skip or not target.is_active or target.owner == attacker.owner
                or not attacker.is_active or attacker.position is None
                or manhattan(target.position, attacker.position) != 1       # type: ignore[arg-type]
                or not can_react(ctx, target, rules.counter_ep)):
            continue
        _spend_reaction(ctx, target, rules.counter_ep)
        state.players[target.owner].stats.counters += 1
        ctx.emit(Ev.COUNTER_ATTACKED, unit_id=target.id, target=attacker.id)
        _reaction_strike(ctx, target, attacker, "反击", cause="counter")
        for hook in COUNTER_HOOKS:
            hook(ctx, target, attacker)
        count += 1
    return count


def on_enter_tile(ctx, mover: UnitState, tile: int) -> bool:
    """移动钩子：有敌人进入警戒单位的四邻时触发一次普通反击。返回移动者是否被击倒。"""
    state = ctx.state
    rules = ctx.registry.ruleset
    guards = [u for u in state.units
              if u.is_active and u.vigilance and u.owner != mover.owner and u.position is not None
              and tile in neighbors(u.position)]
    for guard in sorted(guards, key=lambda u: u.position):  # type: ignore[arg-type,return-value]
        if not can_react(ctx, guard, rules.vigilance_ep):
            continue
        _spend_reaction(ctx, guard, rules.vigilance_ep)
        guard.vigilance = False                 # 触发一次后警戒解除
        ctx.emit(Ev.VIGILANCE_TRIGGERED, unit_id=guard.id, target=mover.id)
        _reaction_strike(ctx, guard, mover, "警戒反击", cause="vigilance")
        if mover.is_defeated:
            return True
    return False
