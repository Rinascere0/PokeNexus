"""战斗结算流水线（设计 04B §1）。

一条含伤害的主动命令固定按以下顺序执行：
1. 目标解析 → 命中快照（格 ID 升序）
2. 拦截（仅直线技能）
3. 逐目标结算：每个目标按技能效果的**声明顺序**处理；施法者中途死亡不取消余下命中
4. 自身 / 射线末端 / 侦察 / 延迟等一次性效果
5. 元素连锁（每条命令最多一次）
6. 全部直接命中之后才处理存活受击者的普通反击

暴露规则：被敌方伤害技能或异常命中的单位，其拥有者得知施法者的身份与位置。
这件事记在 ``attack_launched`` 事件的 ``exposed_to`` 里，事件渲染据此决定给谁看。
"""

from typing import List, Optional, Set

from ..constants import direction_between
from ..enums import ContentKind, ElementType, SkillShape, StatusKind
from ..events import Ev
from ..model_game import GameState
from ..model_units import UnitState
from . import combat_effects as effects
from . import combat_pipeline as pipeline
from . import damage, environment, intel, reaction, status, targeting


def _launch(ctx, unit: UnitState, skill, name: str, element: Optional[str],
            direction: Optional[int], tiles: List[int]):
    """发出攻击开始事件。``exposed_to`` 先留空，结算后再填。"""
    return ctx.emit(Ev.ATTACK_LAUNCHED, unit_id=unit.id, skill_id=skill.id if skill else None,
                    name=name, element=element, direction=direction, tiles=tiles,
                    origin=unit.position, exposed_to=[])


def basic_attack(ctx, action) -> None:
    """强袭：对相邻格的一般属性、威力 0 的攻击，允许未知目标。计入伤害行动次数。"""
    from .combat_delayed import force_wake

    state = ctx.state
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    tile = int(action.target_tile)  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    unit.damage_action_count += 1
    unit.exposed = True
    content = state.tiles[tile]
    # direction：从目标格指向攻击者——被攻击方据此知道攻击来自哪个方向
    launched = _launch(ctx, unit, None, "强袭", "normal", direction_between(tile, unit.position), [tile])
    target_id = content.occupant_id
    if target_id is None and content.content_kind == ContentKind.DORMANT_UNIT:
        target_id = content.content_payload
    if target_id is None:
        effects.resolve_content_hit(ctx, unit, tile)      # 空格 / 资源 / 陷阱 / 裂隙
        return
    target = state.units[target_id]  # type: ignore[arg-type]
    launched.data["exposed_to"] = [target.owner]
    if target.owner == unit.owner:
        if target.is_dormant:                             # 己方休眠单位：不受伤、不激活
            intel.note_own_dormant(state, unit.owner, tile)
            ctx.emit(Ev.DAMAGE, target=target.id, source=unit.id, amount=0, absorbed=0, damage=0,
                     immune=True, guarded=False, element="normal", name="强袭", skill_id=None,
                     cause="basic_attack", friendly=True)
        return
    was_dormant = target.is_dormant
    was_asleep = target.has_status(StatusKind.SLEEP)
    damage.strike(ctx, unit, target, damage.AttackSpec(
        ElementType.NORMAL, 0, "强袭", is_skill=False, cause="basic_attack"))
    intel.locate_unit(state, target.owner, unit)          # 被攻击方得知攻击者的方向与属性/定位
    intel.locate_unit(state, unit.owner, target)          # 攻击者得到真实结果：命中的是什么、在哪里
    if was_dormant:
        if not target.is_defeated:
            force_wake(ctx, target)                       # 存活则自动激活；本次不得反击
    elif target.is_active and not was_asleep:             # 受击那一刻在睡眠：惊醒但不反击
        reaction.resolve_counters(ctx, unit, [target], set(), no_counter=False)


def cast_skill(ctx, action) -> None:
    state = ctx.state
    registry = ctx.registry
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    skill = registry.skills[action.skill_id]
    ctx.source_unit_id = unit.id
    if unit.has_status(StatusKind.ELECTRIFIED):          # 感电在技能施放时解除
        status.remove(ctx, unit, StatusKind.ELECTRIFIED, reason="consumed")
    if skill.is_damage:
        unit.damage_action_count += 1
    origin = int(unit.position)  # type: ignore[arg-type]
    target_unit_id = targeting.resolve_unit_ref(state, ctx.actor, action.target_unit)
    snapshot = targeting.resolve(state, registry, unit, skill, action.target_tile, target_unit_id)
    hits = reaction.apply_intercepts(ctx, unit, snapshot.hits, skill)
    launched = _launch(ctx, unit, skill, skill.name,
                       skill.element.name.lower() if skill.element is not None else None,
                       snapshot.direction, list(snapshot.covered))
    weakened = unit.has_status(StatusKind.WEAKEN)
    struck = []  # type: List[UnitState]
    skip = set()  # type: Set[int]
    exposed_to = set()  # type: Set[int]
    dealt = False
    chained = False
    by_tile = dict((hit.tile, hit) for hit in hits)
    for tile in sorted(set(snapshot.covered) | set(by_tile)):
        hit = by_tile.get(tile)
        target = state.units[hit.unit_id] if hit is not None and hit.unit_id is not None else None
        if target is None and hit is not None and hit.content_kind != ContentKind.NONE:
            effects.resolve_content_hit(ctx, unit, tile)
        if target is not None and target is not unit:
            if pipeline.run_target_effects(ctx, unit, skill, target, origin, snapshot.direction,
                                           skip, exposed_to, hit is not None and hit.intercepted):
                dealt = True
            if target.owner != unit.owner:
                intel.locate_unit(state, unit.owner, target)  # 攻击者得到真实结果：命中的是什么、在哪里
            if target.owner != unit.owner and target.is_active:
                struck.append(target)
                if skill.is_damage:                       # 被伤害技能命中：施法者对其拥有者暴露
                    intel.reveal_identity(state, target.owner, unit)
                    exposed_to.add(target.owner)
                if skill.element == ElementType.ELECTRIC and not chained:
                    chained = environment.conduct(ctx, unit, target)
        pipeline.tile_effects(ctx, unit, skill, tile)
    ctx.source_unit_id = unit.id
    pipeline.run_global_effects(ctx, action, unit, skill, hits, snapshot)
    launched.data["exposed_to"] = sorted(exposed_to)
    _note_empty_target(state, ctx.actor, action, skill, snapshot)
    if weakened and dealt:
        status.remove(ctx, unit, StatusKind.WEAKEN, reason="consumed")
    if skill.is_damage and not skill.is_delayed:
        if unit.is_active:
            unit.exposed = True                           # 直到其下一次主动移动或轮末
        reaction.resolve_counters(ctx, unit, struck, skip, no_counter=skill.no_counter)


def _note_empty_target(state: GameState, actor: int, action, skill, snapshot) -> None:
    """单体技能指向了玩家以为有敌人的格，实际上空无一物：他从此确知这一格是空的。"""
    tile = action.target_tile
    if skill.shape in (SkillShape.MELEE, SkillShape.TARGET) and tile is not None:
        if tile in snapshot.covered and not any(hit.tile == tile for hit in snapshot.hits):
            intel.note_tile_hit(state, actor, tile)
