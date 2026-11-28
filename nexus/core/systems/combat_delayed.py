"""延迟技能（预知未来）与被击唤醒（规则书 §8；设计 04B §1.8）。

预知未来在施放时登记：保存施放时的攻击力、威力与天气加成，以及原目标格与单位 ID。
下一轮开始时：目标仍存活（激活）且位于原格才命中，防御与属性取**结算时**状态；
施法者死亡不取消；不触发反击。
"""

from typing import List

from ..enums import ElementType, StatusKind, UnitLife
from ..events import Ev
from ..model_units import UnitState
from . import damage, stability


class CasterProxy(object):
    """结算延迟技能时代替施法者：用施放时保存的攻击力，没有任何异常。"""

    __slots__ = ("id", "owner", "atk", "types", "is_active", "position", "species_id")

    def __init__(self, caster: UnitState, atk: int) -> None:
        self.id = caster.id
        self.owner = caster.owner
        self.atk = atk
        self.types = list(caster.types)
        self.is_active = False
        self.position = None
        self.species_id = caster.species_id

    def has_status(self, _kind: StatusKind) -> bool:
        return False


def force_wake(ctx, unit: UnitState) -> None:
    """敌方休眠单位被击后存活：自动激活（EP = 初始值）。不计入己方的"唤醒"统计。"""
    state = ctx.state
    tile = unit.position
    assert tile is not None
    state.tiles[tile].clear_content()
    state.tiles[tile].occupant_id = unit.id
    unit.life = UnitLife.ACTIVE
    unit.located = True
    unit.ep = min(int(ctx.registry.ruleset.ep_initial), unit.max_ep)
    ctx.emit(Ev.UNIT_AWAKENED, unit_id=unit.id, tile=tile, owner=unit.owner, forced=True)
    stability.settle(ctx)


def resolve_delayed(ctx) -> None:
    """轮始钩子：结算到期的延迟技能。"""
    state = ctx.state
    registry = ctx.registry
    due = [entry for entry in state.delayed if entry.due_round <= state.round]  # type: List
    if not due:
        return
    state.delayed = [entry for entry in state.delayed if entry.due_round > state.round]
    for entry in sorted(due, key=lambda item: (item.action_id, item.target_tile)):
        target = state.units[entry.target_unit_id]
        caster = state.units[entry.caster_id]
        skill = registry.skills[entry.skill_id]
        ctx.source_unit_id = caster.id
        if not (target.is_active and target.position == entry.target_tile):
            ctx.emit(Ev.DELAYED_MISSED, caster=caster.id, target=target.id,
                     tile=entry.target_tile, skill_id=skill.id)
            continue
        ctx.emit(Ev.DELAYED_RESOLVED, caster=caster.id, target=target.id,
                 tile=entry.target_tile, skill_id=skill.id)
        element = ElementType[entry.element] if entry.element is not None else None
        damage.strike(ctx, CasterProxy(caster, entry.atk), target, damage.AttackSpec(
            element=element, power=entry.power, name=skill.name, skill_id=skill.id,
            is_skill=False, cause="delayed"))          # 天气加成已保存在威力里，不重复应用
