"""战斗流水线的中段：对每个命中目标按声明顺序执行效果，以及只执行一次的全局效果。

效果顺序约定：``damage`` 必须声明在它附带的异常之前——附带异常是否生效取决于同一次命中里
伤害是否造成了正 HP 损失、是否被守住挡下。
"""

from typing import Any, Dict, List, Optional, Set

from ..enums import FieldKind, StatusKind
from ..events import Ev
from ..model_units import UnitState
from . import combat_effects as effects
from . import damage, environment, fusion, growth, intel, status


def _spec(skill, effect: Dict[str, Any]) -> damage.AttackSpec:
    return damage.AttackSpec(
        skill.element, int(effect["power"]), skill.name, skill_id=skill.id, is_skill=True,
        bonus_if_target_statused=int(effect.get("bonus_if_target_statused", 0)), cause=skill.id)


def run_target_effects(ctx, caster: UnitState, skill, target: UnitState, origin: int,
                       direction: Optional[int], skip: Set[int], exposed_to: Set[int],
                       intercepted: bool = False) -> bool:
    """对一个单位目标执行"命中"效果。返回是否造成了直接伤害。

    ``intercepted``：这一发是被该单位拦截下来的——它承受的 HP 损失计入"拦截"的支援余量。

    ``skip``：收集本次不得反击的目标；``exposed_to``：收集得知施法者身份与位置的玩家。
    """
    hostile = target.owner != caster.owner
    info = {"hp_loss": None, "guarded": False}  # type: Dict[str, Any]
    dealt = False
    for effect in skill.effects:
        if effect.get("on") != "hit":
            continue
        op = effect["op"]
        if op == "damage":
            if not hostile:
                continue                                # 友军默认不受伤
            was_dormant = target.is_dormant
            was_asleep = target.has_status(StatusKind.SLEEP)
            info = damage.strike(ctx, caster, target, _spec(skill, effect))
            ctx.source_unit_id = caster.id
            dealt = True
            if intercepted:
                growth.note_intercept(ctx, target, int(info["hp_loss"]))
            if was_dormant and not target.is_defeated:
                from .combat_delayed import force_wake
                force_wake(ctx, target)
                skip.add(target.id)                     # 刚被唤醒：本次不得反击
            if was_asleep and target.is_active:
                skip.add(target.id)                     # 受伤惊醒，但受击那一刻在睡眠：这次不反击
        elif op == "status":
            if not hostile or not target.is_active:
                continue
            hp_loss = info.get("hp_loss")
            allowed = effect["condition"] == "always" or (
                hp_loss is not None and hp_loss > 0 and not info["guarded"])
            if allowed:
                status.apply(ctx, target, StatusKind[str(effect["kind"]).upper()], source_unit_id=caster.id)
                exposed_to.add(target.owner)
        elif op == "push":
            if hostile:
                effects.push(ctx, origin, target, effect, direction)
        elif op in ("heal", "restore_ep"):
            if not hostile and target.is_active:
                ctx.source_unit_id = caster.id
                effects.beneficial(ctx, target, effect)
    return dealt


def _field(effect: Dict[str, Any]) -> FieldKind:
    return FieldKind[str(effect["kind"]).upper()]


def run_global_effects(ctx, action, caster: UnitState, skill, hits: List, snapshot) -> None:
    """只执行一次的效果：自身、自身格、射线末端、全图清除、侦察、延迟登记。"""
    for effect in skill.effects:
        on = effect.get("on")
        op = effect["op"]
        if on == "self":
            effects.self_effect(ctx, caster, effect)
        elif on == "self_tile":
            environment.set_field(ctx, caster.position, _field(effect), caster.owner, caster.id)
        elif on == "ray_end" and snapshot.ray_end is not None:
            environment.set_field(ctx, snapshot.ray_end, _field(effect), caster.owner, caster.id)
        elif op == "scout":
            for tile in action.payload.get("scout_tiles", []):
                result = intel.scout_tile(ctx.state, ctx.actor, int(tile))
                ctx.emit(Ev.SCOUTED, unit_id=caster.id, **result)
        elif op == "delayed_damage":
            for hit in hits:
                target = ctx.state.units[hit.unit_id] if hit.unit_id is not None else None
                if target is not None and target.owner != caster.owner:
                    effects.schedule_delayed(ctx, caster, skill, effect, target)


def tile_effects(ctx, caster: UnitState, skill, tile: int) -> None:
    """作用在命中格上的效果：创建/替换局部场地。即使伤害被护盾抵消也执行。"""
    for effect in skill.effects:
        if effect.get("on") != "hit_tile":
            continue
        if effect["op"] == "field":
            kind = fusion.replace_field(ctx, caster, _field(effect))     # 绿洲链接：潮湿改为草场
            environment.set_field(ctx, tile, kind, caster.owner, caster.id)


def clear_fields(ctx, kind: FieldKind) -> None:
    """清除棋盘上某一类的全部局部场地（下雨清火焰、技能清除等）。"""
    for index, tile in enumerate(ctx.state.tiles):
        if tile.field == kind:
            environment.clear_field(ctx, index, reason="cleared")
