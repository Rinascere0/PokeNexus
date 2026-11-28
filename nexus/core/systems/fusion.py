"""超融合链接（规则书 §9；设计 04C §4）。

- LINK：第 5 轮起，每方每局一次；两只不同的己方激活存活单位，曼哈顿距离 ≤ 4，
  属性/定位满足某个链接的要求（多项符合时由玩家选）
- 任一成员死亡即失效（见 damage.knock_out），不可替换。建立后属性/定位变化不解除链接，
  但每次触发仍按两只单位**当时**的属性/定位判定谁是电方、水方、防御方……
- 每个链接每轮最多触发一次，触发时再检查双方距离 ≤ 4
- 对手在效果**首次触发后**才知道链接类型（投影里的 opponent.link_id）
"""

from typing import List, Optional, Tuple

from ..constants import manhattan, neighbors
from ..enums import ElementType, FieldKind, Role
from ..events import Ev
from ..model_game import FusionLink, GameState
from ..model_units import UnitState
from . import combat_effects, damage, growth


def tags(unit: UnitState) -> Tuple[str, ...]:
    """单位当前可用于链接匹配的标签：属性名 + 定位名（小写）。"""
    return tuple(t.name.lower() for t in unit.types) + (unit.role.name.lower(),)


def options(registry, unit_a: UnitState, unit_b: UnitState) -> List[str]:
    """这两只单位当前可以组成的链接 ID（按链接 ID 字典序）。"""
    return sorted(link_id for link_id, fusion in registry.fusions.items()
                  if fusion.satisfied_by(tags(unit_a), tags(unit_b)))


def establish(ctx, unit_a: UnitState, unit_b: UnitState, link_id: str) -> None:
    state = ctx.state
    player = ctx.player()
    low, high = sorted((unit_a.id, unit_b.id))
    player.fusion = FusionLink(link_id=link_id, unit_a=low, unit_b=high, round_established=state.round)
    player.link_used = True
    ctx.emit(Ev.LINK_ESTABLISHED, player=player.id, link_id=link_id,
             name=ctx.registry.fusions[link_id].name, unit_a=low, unit_b=high)


def linked(state: GameState, rules, player_id: int):
    """该玩家当前"可触发"的链接：(成员 A, 成员 B, 链接)。成员死亡或相距超过 link.range 时为 None。"""
    link = state.players[player_id].fusion
    if link is None:
        return None
    first, second = state.units[link.unit_a], state.units[link.unit_b]
    if not (first.is_active and second.is_active and first.position is not None
            and second.position is not None):
        return None
    if manhattan(first.position, second.position) > int(rules.link_range):
        return None
    return first, second, link


def ready(ctx, link, same_action: bool = False) -> bool:
    """本链接本轮是否还能触发。``same_action``：同一条命令里的后续命中仍算同一次触发（火翼）。"""
    if link.last_triggered_round != ctx.state.round:
        return True
    return same_action and link.last_action_id == ctx.action_id


def trigger(ctx, link) -> None:
    """链接发动：记下本轮已触发，并发一个双方都看得到的事件（对手由此得知链接类型）。"""
    link.last_triggered_round = ctx.state.round
    link.last_action_id = ctx.action_id
    ctx.is_chain = True
    ctx.emit(Ev.LINK_TRIGGERED, player=ctx.state.units[link.unit_a].owner, link_id=link.link_id,
             name=ctx.registry.fusions[link.link_id].name, unit_a=link.unit_a, unit_b=link.unit_b)
    ctx.is_chain = False


def _is_member(unit: UnitState, trio) -> bool:
    return unit.id in (trio[0].id, trio[1].id)


def _partner(trio, unit: UnitState) -> UnitState:
    return trio[1] if unit.id == trio[0].id else trio[0]


# ------------------------------------------------------------------ 六个链接的触发
def conduction(ctx, caster: UnitState, target: UnitState) -> bool:
    """导电网络：电方的电技能命中潮湿目标 → 替代普通传导：向相邻潮湿敌人传导 1 固定伤害，电方恢复 1 EP。"""
    state = ctx.state
    trio = linked(state, ctx.registry.ruleset, caster.owner)
    if (trio is None or trio[2].link_id != "conductive_network" or not ready(ctx, trio[2])
            or not _is_member(caster, trio) or ElementType.ELECTRIC not in caster.types):
        return False
    other = None  # type: Optional[UnitState]
    for tile in neighbors(target.position):
        unit = state.unit_at(tile)
        if unit is not None and unit.owner != caster.owner and state.tiles[tile].field == FieldKind.WET:
            other = unit
            break                                   # 格 ID 最小者
    if other is None:
        return False                               # 没有相邻潮湿敌人：不触发，也不恢复 EP
    trigger(ctx, trio[2])
    ctx.is_chain = True
    ctx.emit(Ev.CHAIN_CONDUCTED, source_unit=target.id, target=other.id, link_id=trio[2].link_id)
    damage.fixed_damage(ctx, other, int(ctx.registry.ruleset.conduction_damage),
                        source_unit_id=caster.id, cause="conduction")
    ctx.is_chain = False
    combat_effects.restore_ep(ctx, caster, 1, reason="link")
    return True


def damage_bonus(ctx, attacker: UnitState, target: UnitState, spec) -> int:
    """火翼：火方每轮首次火技能，直接伤害 +1（该技能的每一次命中都算）。"""
    trio = linked(ctx.state, ctx.registry.ruleset, attacker.owner)
    if (trio is None or trio[2].link_id != "fire_wing" or not _is_member(attacker, trio)
            or spec.element != ElementType.FIRE or not spec.is_skill
            or ElementType.FIRE not in attacker.types):
        return 0
    if not ready(ctx, trio[2], same_action=True):
        return 0
    trigger(ctx, trio[2])
    return 1


def replace_field(ctx, caster: UnitState, kind: FieldKind) -> FieldKind:
    """绿洲：水方施加潮湿时，该格改为草场（替代，不并存）。返回实际落地的场地。"""
    trio = linked(ctx.state, ctx.registry.ruleset, caster.owner)
    if (kind != FieldKind.WET or trio is None or trio[2].link_id != "oasis"
            or not _is_member(caster, trio) or ElementType.WATER not in caster.types
            or not ready(ctx, trio[2])):
        return kind
    trigger(ctx, trio[2])
    return FieldKind.GRASS


def after_intercept(ctx, interceptor: UnitState, original) -> None:
    """攻守相济：防御方拦截后，攻击方恢复 1 EP。"""
    trio = linked(ctx.state, ctx.registry.ruleset, interceptor.owner)
    if (trio is None or trio[2].link_id != "offense_defense" or interceptor.role != Role.DEFENSE
            or not ready(ctx, trio[2])):
        return
    attacker = _partner(trio, interceptor)
    if attacker.role != Role.ATTACK:
        return
    trigger(ctx, trio[2])
    combat_effects.restore_ep(ctx, attacker, 1, reason="link")


def after_heal(ctx, source, target: UnitState, gained: int) -> None:
    """精神网络：支援方每轮首次治疗另一只链接伙伴时，额外回复 1 HP。"""
    if source is None or gained <= 0 or source.role != Role.SUPPORT:
        return
    trio = linked(ctx.state, ctx.registry.ruleset, source.owner)
    if trio is None or trio[2].link_id != "mind_network" or target.id != _partner(trio, source).id \
            or not ready(ctx, trio[2]):
        return
    trigger(ctx, trio[2])                          # 先记下"本轮已触发"：额外的这次回复不会再触发自己
    damage.heal(ctx, target, 1, source_unit_id=source.id, cause="link")


def after_xp(ctx, unit: UnitState, xp: int, source: str) -> None:
    """共同成长：其中一只取得 XP 时，另一只 +1 XP（额外 XP 不再触发自身）。"""
    if source == "link":
        return
    trio = linked(ctx.state, ctx.registry.ruleset, unit.owner)
    if trio is None or trio[2].link_id != "grow_together" or not ready(ctx, trio[2]):
        return
    trigger(ctx, trio[2])
    growth.gain(ctx.state, _partner(trio, unit), xp=1, source="link", events=ctx)
