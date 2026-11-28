"""异常状态（规则书 §5.2）。

| 状态 | 持续（轮末次数） | 效果 |
|---|---|---|
| 灼烧 / 中毒 | 2 / 3 | 轮末固定 1 伤害 |
| 感电 | 2 | 下次主动技能 EP +1，施放后解除（扣费时处理） |
| 束缚 | 1 | MOV −1，最低 1 |
| 冰冻 | 1 | 不能主动移动 |
| 睡眠 | 1 | 不能主动行动或反击；受伤即醒 |
| 挑衅 | 1 | 不能使用非伤害技能 |
| 虚弱 | 2 | 下次主动伤害 −1，触发后解除 |
| 标记 | 2 | 不能借草丛/烟雾隐藏 |
| 寄生 | 2 | 轮末固定 1 伤害；施加者存活则回复等量 |
| 守住 | 1 | 抵消下一次直接攻击伤害及其附带异常 |

- 同名不叠加，只刷新时长；持续时间把当前轮末算在内
- 异常只挂在激活单位上
- 冰冻/睡眠解除后直到**下一轮结束**免疫这两种状态
"""

from typing import Optional

from ..enums import FieldKind, StatusKind
from ..events import Ev
from ..model_units import StatusInstance, UnitState

_CONTROL = (StatusKind.FREEZE, StatusKind.SLEEP)


def can_apply(state, unit: UnitState, kind: StatusKind) -> bool:
    if not unit.is_active:
        return False
    if kind in _CONTROL and state.round <= unit.control_immunity_until:
        return False
    return True


def apply(ctx, unit: UnitState, kind: StatusKind, source_unit_id: Optional[int] = None) -> bool:
    """施加异常；同名只刷新时长。返回是否生效。"""
    state = ctx.state
    if not can_apply(state, unit, kind):
        return False
    remaining = ctx.registry.ruleset.status_duration(kind)
    instance = unit.get_status(kind)
    if instance is None:
        unit.statuses.append(StatusInstance(kind=kind, source_unit_id=source_unit_id, remaining=remaining))
    else:
        instance.remaining = remaining
        if source_unit_id is not None:
            instance.source_unit_id = source_unit_id
    ctx.emit(Ev.STATUS_APPLIED, unit_id=unit.id, status=kind.name.lower(),
             source_unit_id=source_unit_id, remaining=remaining)
    return True


def remove(ctx, unit: UnitState, kind: StatusKind, reason: str = "expired") -> bool:
    """移除异常。冰冻/睡眠一旦解除（到期或被伤害打断）就进入免疫窗口。"""
    instance = unit.get_status(kind)
    if instance is None:
        return False
    unit.statuses.remove(instance)
    if kind in _CONTROL:
        unit.control_immunity_until = ctx.state.round + 1
    ctx.emit(Ev.STATUS_EXPIRED, unit_id=unit.id, status=kind.name.lower(), reason=reason)
    return True


def wake(ctx, unit: UnitState) -> bool:
    """受伤唤醒。"""
    return remove(ctx, unit, StatusKind.SLEEP, reason="damage")


def round_end_tick(ctx) -> None:
    """轮末第一段：按单位所在格 ID 升序结算异常与所在格场地。死亡立即处理。"""
    from . import damage

    state = ctx.state
    rules = ctx.registry.ruleset
    ordered = sorted((u for u in state.units if u.is_active and u.position is not None),
                     key=lambda u: u.position)  # type: ignore[arg-type,return-value]
    for unit in ordered:
        for kind in (StatusKind.BURN, StatusKind.POISON, StatusKind.LEECH):
            instance = unit.get_status(kind)
            if instance is None:
                continue
            lost = damage.fixed_damage(ctx, unit, rules.status_tick_damage,
                                       source_unit_id=instance.source_unit_id, cause=kind.name.lower())
            if kind == StatusKind.LEECH and lost > 0 and instance.source_unit_id is not None:
                source = state.units[instance.source_unit_id]
                if source.is_active:
                    damage.heal(ctx, source, lost, source_unit_id=source.id, cause="leech")
            if unit.is_defeated:
                break
        if unit.is_defeated or unit.position is None:
            continue
        field = state.tiles[unit.position].field
        if field == FieldKind.FIRE and not unit.fire_hit_this_round:
            unit.fire_hit_this_round = True
            damage.fixed_damage(ctx, unit, rules.fire_field_damage, cause="fire_field")
        elif field == FieldKind.GRASS and unit.hp < unit.max_hp:
            damage.heal(ctx, unit, rules.grass_field_heal, cause="grass_field")


def round_end_expire(ctx) -> None:
    """轮末第二段：递减异常持续时间；到期的移除。"""
    for unit in ctx.state.units:
        if not unit.is_active:
            continue
        for instance in list(unit.statuses):
            instance.remaining -= 1
            if instance.remaining <= 0:
                remove(ctx, unit, instance.kind, reason="expired")
