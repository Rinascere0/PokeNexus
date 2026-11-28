"""培养（规则书 §6；设计 04C §1.1–1.4）：进化、辉石、专精、学习机在真值上的结算。

合法性（只读投影）在 engine/validator_growth.py；命令被接受后才到这里。
- 进化保留伤势差（最大 HP 与当前 HP 各 +2）、EP、异常、位置与已有技能；新属性与移动类型即时生效
- 技能槽：基础 3、进化后 4。新技能必进槽；槽满时替换一个非进化专属技能，且至少保留一个伤害技能
- 辉石：+2 最大 HP 与当前 HP，期间不能进化；解除后截断当前 HP，当轮不能进化，卡不退
- 专精：ATK +1 / ARM +1 / EP 上限 +1（不立即补 EP），每单位一次，不产生 XP/RP
"""

from typing import List, Optional

from ..events import Ev
from ..model_units import UnitState
from . import cards, growth


def slots_for(stage: int, rules) -> int:
    return int(rules["evolved_skill_slots"]) if stage >= 1 else int(rules["base_skill_slots"])


def learn_skill(unit: UnitState, skill_id: str, exclusive: bool, replace: Optional[str]) -> Optional[str]:
    """把技能放进槽位：有空位就追加，否则顶掉 ``replace``（新技能排在最后，与形态数据一致）。
    返回被替换掉的技能 ID（没有则 None）。"""
    if replace is not None:
        index = unit.skills.index(replace)
        del unit.skills[index]
        del unit.skill_exclusive[index]
    unit.skills.append(skill_id)
    unit.skill_exclusive.append(exclusive)
    return replace


def evolve(ctx, unit: UnitState, evolution, card_instance: Optional[int], replace: Optional[str]) -> None:
    state = ctx.state
    player = ctx.player()
    rules = ctx.registry.ruleset.growth
    previous = unit.species_id
    unit.xp -= int(evolution.xp_cost)
    if card_instance is not None:                       # 进化石与碎片二选一
        cards.to_discard(state, player, card_instance)
    else:
        player.fragments -= int(evolution.fragment_cost)
    unit.species_id = evolution.to
    unit.stage += 1
    delta = int(rules["evolve_hp_delta"])
    unit.max_hp += delta
    unit.hp += delta                                    # 保留伤势差
    for stat in ("atk", "arm", "mov"):
        if stat in evolution.stat_delta:
            setattr(unit, stat, getattr(unit, stat) + int(evolution.stat_delta[stat]))
    if evolution.type_override is not None:
        unit.types = list(evolution.type_override)
    if evolution.movement_override is not None:
        unit.movement = evolution.movement_override
    forgotten = learn_skill(unit, evolution.new_skill, True, replace)
    unit.evolved_round = state.round
    player.stats.evolves += 1
    growth.note_evolve(ctx, unit)                       # 首次进化 +1 RP
    ctx.emit(Ev.EVOLVED, unit_id=unit.id, from_species=previous, to=unit.species_id, stage=unit.stage,
             new_skill=evolution.new_skill, replaced=forgotten)


def equip_eviolite(ctx, unit: UnitState) -> None:
    delta = int(ctx.registry.ruleset.growth["eviolite_hp_delta"])
    unit.eviolite = True
    unit.max_hp += delta
    unit.hp += delta
    ctx.player().stats.eviolites += 1
    ctx.emit(Ev.EVIOLITE_EQUIPPED, unit_id=unit.id, amount=delta)


def unequip_eviolite(ctx, unit: UnitState) -> None:
    delta = int(ctx.registry.ruleset.growth["eviolite_hp_delta"])
    unit.eviolite = False
    unit.max_hp -= delta
    unit.hp = min(unit.hp, unit.max_hp)
    unit.eviolite_removed_round = ctx.state.round      # 解除当轮不能进化
    ctx.emit(Ev.EVIOLITE_REMOVED, unit_id=unit.id, amount=delta)


def specialize(ctx, unit: UnitState, route: str) -> None:
    rules = ctx.registry.ruleset.growth
    player = ctx.player()
    unit.xp -= int(rules["specialize_xp"])
    player.fragments -= int(rules["specialize_fragments"])
    if route == "atk":
        unit.atk += 1
    elif route == "arm":
        unit.arm += 1
    else:
        unit.max_ep += 1
    unit.specialized = True
    unit.specialization = route
    ctx.emit(Ev.SPECIALIZED, unit_id=unit.id, specialization=route)


def learn(ctx, unit: UnitState, skill_id: str, card_instance: int, replace: Optional[str]) -> None:
    forgotten = learn_skill(unit, skill_id, False, replace)
    cards.to_discard(ctx.state, ctx.player(), card_instance)
    ctx.emit(Ev.SKILL_LEARNED, unit_id=unit.id, skill_id=skill_id, replaced=forgotten)


def replaced_skill(choice_ids: List[str]) -> Optional[str]:
    """命令里随附的替换选择 ``replace:<旧技能ID>``；没有则 None。"""
    for item in choice_ids:
        if item.startswith("replace:"):
            return item[len("replace:"):]
    return None
