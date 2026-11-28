"""投影：格、己方单位、敌方单位档案。

- 己方单位：完整数据；未定位的休眠伙伴位置为 None
- 格：地形、公开清理状态、场地、控制、己方占据、当前可见的敌方令牌、私人情报快照
- 敌方单位：只按令牌与档案输出；身份未揭示时不输出真实单位 ID
"""

from typing import Any, Dict

from ..data.registry import DataRegistry
from ..enums import ContentKind, ContributionKind, FieldKind, IntelLevel
from ..model_game import GameState, PlayerState
from ..model_units import UnitIntel, UnitState

_TRAPS = (ContentKind.VOLTORB, ContentKind.DECOY)


def own_unit_view(state: GameState, registry: DataRegistry, unit: UnitState) -> Dict[str, Any]:
    species = registry.species[unit.species_id]
    located = unit.is_active or unit.located
    skills = []
    for idx, skill_id in enumerate(unit.skills):
        skill = registry.skills[skill_id]
        skills.append({
            "id": skill_id, "name": skill.name, "ap": skill.ap, "ep": skill.ep,
            "element": skill.element.name.lower() if skill.element is not None else None,
            "is_damage": skill.is_damage, "is_delayed": skill.is_delayed,
            "shape": skill.shape.name.lower(), "range": skill.range,
            "projectile": skill.projectile.name.lower(), "target_filter": skill.target_filter,
            "no_counter": skill.no_counter, "effects": [dict(eff) for eff in skill.effects],
            "exclusive": bool(idx < len(unit.skill_exclusive) and unit.skill_exclusive[idx]),
        })
    evolves = [dict({"to": evo.to, "name": registry.species[evo.to].name, "xp_cost": evo.xp_cost,
                     "fragment_cost": evo.fragment_cost, "new_skill": evo.new_skill})
               for evo in species.evolutions]
    growth = registry.ruleset.growth
    return {
        "id": unit.id, "species_id": unit.species_id, "name": species.name,
        "base_species_id": unit.base_species_id, "stage": unit.stage,
        "types": [t.name.lower() for t in unit.types], "role": unit.role.name.lower(),
        "movement": unit.movement.name.lower(), "partner_kind": unit.partner_kind.name.lower(),
        "life": unit.life.name, "position": unit.position if located else None, "located": located,
        "can_act": unit.can_act(), "can_move": unit.can_move(),
        "hp": unit.hp, "max_hp": unit.max_hp, "atk": unit.atk, "arm": unit.arm, "mov": unit.mov,
        "effective_mov": unit.effective_mov, "ep": unit.ep, "max_ep": unit.max_ep,
        "xp": unit.xp, "rp": unit.rp,
        "contributions": _contributions(unit.contributions),
        "skills": skills, "evolves": evolves,
        "skill_slots": int(growth["evolved_skill_slots"] if unit.stage >= 1 else growth["base_skill_slots"]),
        "eviolite": unit.eviolite, "eviolite_removed_round": unit.eviolite_removed_round,
        "specialized": unit.specialized, "specialization": unit.specialization,
        "active_actions": unit.active_action_count, "damage_actions": unit.damage_action_count,
        "reaction_used": unit.reaction_used, "vigilance": unit.vigilance,
        "statuses": [dict({"kind": s.kind.name.lower(), "remaining": s.remaining, "source": s.source_unit_id})
                     for s in unit.statuses],
        "shield": unit.shield, "movement_bonus": unit.movement_bonus, "exposed": unit.exposed,
        "relic_contributions": list(unit.relic_contributions),
    }


def _contributions(mask: int):
    return [k.name.lower() for k in ContributionKind if int(mask) & int(k)]


def tile_view(state: GameState, registry: DataRegistry, me: PlayerState, tile: int) -> Dict[str, Any]:
    content = state.tiles[tile]
    field = None
    if content.field != FieldKind.NONE:
        field = {"kind": content.field.name.lower(), "owner": content.field_owner,
                 "remaining": content.field_remaining}
    out = {"id": tile, "terrain": content.terrain.name.lower(), "cleared": content.cleared,
           "claim_owner": content.claim_owner, "field": field,
           "occupant": None, "own_unit": None, "intel": None}
    if content.occupant_id is not None:
        occupant = state.units[content.occupant_id]
        if occupant.owner == me.id:
            out["occupant"] = occupant.id
            out["own_unit"] = occupant.id
        else:
            record = me.unit_intel.get(occupant.id)
            if record is not None and record.current_visible:
                out["occupant"] = me.token_by_unit.get(occupant.id)
    else:
        dormant = state.dormant_at(tile)
        if dormant is not None and dormant.owner == me.id and dormant.located:
            out["own_unit"] = dormant.id
    record = me.tile_intel.get(tile)
    if record is not None and record.level > IntelLevel.L0:
        info = {"level": record.level.name, "contacted": record.contacted}  # type: Dict[str, Any]
        if record.level >= IntelLevel.L1:
            info["clue"] = record.clue
        if record.level >= IntelLevel.L2:
            kind = record.content_kind
            if kind in _TRAPS:
                info["kind"] = record.trap_type.name.lower() if record.trap_type else "danger"
            elif kind is not None:
                info["kind"] = kind.name.lower()
            else:
                info["kind"] = None
        if record.level >= IntelLevel.L2 and record.unit_token:
            info["unit_token"] = record.unit_token       # 格里的敌方休眠单位在本人视角下的令牌
        if record.level >= IntelLevel.L3:
            if record.trap_type is not None:
                info["trap"] = record.trap_type.name.lower()
            if record.content_kind == ContentKind.ITEM and record.content_payload in state.card_defs:
                info["item"] = state.card_defs[record.content_payload]
        out["intel"] = info
    return out


def enemy_unit_view(state: GameState, registry: DataRegistry, me: PlayerState,
                    record: UnitIntel) -> Dict[str, Any]:
    unit = state.units[record.unit_id]
    known = record.species_known
    out = {"token": me.token_by_unit[record.unit_id],
           "unit_id": record.unit_id if known else None,
           "visible": record.current_visible,
           "position": record.last_position if record.current_visible else None,
           "last_position": record.last_position,
           "last_seen_revision": record.last_seen_revision,
           "level": record.level.name, "species_known": known,
           "defeated": unit.is_defeated,
           "species_id": None, "name": "未知", "types": [], "role": None,
           "movement": None, "stats": None, "skills": [], "eviolite": None}
    # 属性/定位/移动类型来自选秀时的公开信息（暗牌也公开这些）
    brief = registry.species[unit.base_species_id]
    out["types"] = [t.name.lower() for t in brief.types]
    out["role"] = brief.role.name.lower()
    out["movement"] = brief.movement.name.lower()
    if known and record.stats is not None:
        snapshot = record.stats
        species = registry.species[snapshot.species_id]
        out["species_id"] = snapshot.species_id
        out["name"] = species.name
        out["types"] = [t.name.lower() for t in snapshot.types]
        out["stats"] = {"hp": snapshot.hp, "max_hp": snapshot.max_hp, "atk": snapshot.atk,
                        "arm": snapshot.arm, "mov": snapshot.mov}
        out["skills"] = list(record.skills)
        out["eviolite"] = record.eviolite
    # 当前可见的敌方单位：看得到它身上的异常（规则书 §5.2"可见其受伤与异常"）；看不见时一概不知
    if record.current_visible and unit.position is not None:
        out["statuses"] = [dict({"kind": s.kind.name.lower(), "remaining": s.remaining}) for s in unit.statuses]
    return out
