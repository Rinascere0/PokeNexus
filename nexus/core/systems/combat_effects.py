"""战斗中的各类效果：格内容命中、推动、自身与增益效果、延迟技能登记。"""

from typing import Any, Dict, Optional

from ..enums import ContentKind, StatusKind
from ..events import Ev
from ..model_game import DelayedSkill
from ..model_units import UnitState
from . import augments, board, damage, intel, stability, status

_TRAPS = (ContentKind.VOLTORB, ContentKind.DECOY)
#: 格内容在事件里的叫法（陷阱不区分种类）
_CONTENT_NAME = {ContentKind.EMPTY: "empty", ContentKind.ITEM: "item", ContentKind.FRAGMENT: "fragment",
                 ContentKind.VOLTORB: "trap", ContentKind.DECOY: "trap"}


def resolve_content_hit(ctx, attacker: UnitState, tile: int) -> None:
    """攻击命中一个未清理格：空格清理、资源破坏、雷电球爆炸、拟态消失、裂隙保留。"""
    state = ctx.state
    player = state.players[attacker.owner]
    content = state.tiles[tile]
    kind = content.content_kind
    if kind == ContentKind.NONE or kind == ContentKind.DORMANT_UNIT:
        return
    if kind == ContentKind.RIFT:
        ctx.emit(Ev.TILE_CLEARED, tile=tile, content="rift", cleared=False)
        intel.note_tile_hit(state, attacker.owner, tile)     # 攻击者得知这里是裂隙
        return
    content.clear_content(attacker.owner)
    intel.note_tile_hit(state, attacker.owner, tile)         # 攻击者得知真实结果（裂隙以外都已清空）
    if kind == ContentKind.EMPTY:
        augments.note_void_cleared(ctx, player)            # 空无之中
    elif kind in (ContentKind.ITEM, ContentKind.FRAGMENT):
        state.map_items.pop(tile, None)
    elif kind in _TRAPS:
        player.stats.traps_triggered += 1
        ctx.emit(Ev.TRAP_TRIGGERED, tile=tile, trap=kind.name.lower(), unit_id=attacker.id)
        if kind == ContentKind.VOLTORB:
            damage.fixed_damage(ctx, attacker, ctx.registry.ruleset.voltorb_damage, cause="voltorb")
    # 清理状态本身公开：内容只写大类，两种陷阱一律记作 "trap"——身份只给踩到的那个人
    ctx.emit(Ev.TILE_CLEARED, tile=tile, content=_CONTENT_NAME[kind], cleared=True,
             destroyed=kind != ContentKind.EMPTY)


def push(ctx, origin: int, target: UnitState, effect: Dict[str, Any],
         direction: Optional[int]) -> bool:
    """推动目标一格（origin 是施放时攻击者所在的格）：目标格必须可停留、无单位、无内容，否则不推。"""
    state = ctx.state
    if not target.is_active or target.position is None:
        return False
    mode = effect.get("mode")
    dest = board.push_destination(origin, target.position,
                                  direction=direction if mode == "along_ray" else None)
    if dest is None:
        return False
    tile = state.tiles[dest]
    if not (tile.cleared and tile.occupant_id is None and board.unit_can_stand(target, tile)):
        return False
    origin = target.position
    state.tiles[origin].occupant_id = None
    target.position = dest
    tile.occupant_id = target.id
    ctx.emit(Ev.PUSHED, unit_id=target.id, origin=origin, destination=dest)
    stability.settle(ctx)                           # 推拉立即更新站位与控制
    return True


def add_shield(ctx, unit: UnitState, amount: int) -> int:
    cap = int(ctx.registry.ruleset.shield_cap)
    before = unit.shield
    unit.shield = min(cap, unit.shield + amount)
    gained = unit.shield - before
    if gained:
        ctx.emit(Ev.SHIELD_GAINED, unit_id=unit.id, amount=gained, shield=unit.shield)
    return gained


def restore_ep(ctx, unit: UnitState, amount: int, reason: str) -> int:
    before = unit.ep
    unit.ep = min(unit.max_ep, unit.ep + amount)
    gained = unit.ep - before
    if gained:
        ctx.emit(Ev.EP_RESTORED, unit_id=unit.id, amount=gained, reason=reason)
    return gained


def beneficial(ctx, unit: UnitState, effect: Dict[str, Any]) -> None:
    """作用在友军身上的增益：治疗、恢复 EP。"""
    op = effect["op"]
    if op == "heal":
        damage.heal(ctx, unit, int(effect["amount"]), source_unit_id=ctx.source_unit_id, cause="skill")
    elif op == "restore_ep":
        restore_ep(ctx, unit, int(effect["amount"]), reason="skill")


def self_effect(ctx, caster: UnitState, effect: Dict[str, Any]) -> None:
    op = effect["op"]
    if op == "heal":
        damage.heal(ctx, caster, int(effect["amount"]), source_unit_id=caster.id, cause="skill")
    elif op == "restore_ep":
        restore_ep(ctx, caster, int(effect["amount"]), reason="skill")
    elif op == "shield":
        add_shield(ctx, caster, int(effect["amount"]))
    elif op == "status":
        status.apply(ctx, caster, StatusKind[str(effect["kind"]).upper()], source_unit_id=caster.id)
    elif op == "move_bonus":
        amount = int(effect["amount"])
        caster.movement_bonus = max(caster.movement_bonus, amount)
        ctx.emit(Ev.MOVE_BONUS, unit_id=caster.id, amount=caster.movement_bonus)


def schedule_delayed(ctx, caster: UnitState, skill, effect: Dict[str, Any], target: UnitState) -> None:
    state = ctx.state
    assert target.position is not None
    due = state.round + int(effect["delay_rounds"])
    state.delayed.append(DelayedSkill(
        caster_id=caster.id, target_unit_id=target.id, target_tile=target.position,
        skill_id=skill.id, atk=caster.atk,
        power=int(effect["power"]) + damage.weather_power_delta(state.weather, skill.element),
        element=skill.element.name if skill.element is not None else None,
        due_round=due, action_id=ctx.action_id))
    ctx.emit(Ev.DELAYED_CAST, caster=caster.id, target=target.id, tile=target.position,
             skill_id=skill.id, due_round=due)
