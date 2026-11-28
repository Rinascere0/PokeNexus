"""投影（建局阶段）：选秀、部署、阵容。

这里只输出"该观看者凭公开信息与自己的私有信息应当知道的东西"。
暗牌：所有人看到定位、属性、移动类型；只有拥有者看到身份。
"""

from typing import Any, Dict, List

from ..constants import TILE_COUNT, tile_y
from ..enums import ContentKind, IntelLevel, Phase
from ..model_game import DraftSlot, GameState
from ..data.registry import DataRegistry
from ..systems import board


def _brief(species) -> Dict[str, Any]:
    return {"role": species.role.name.lower(),
            "types": [t.name.lower() for t in species.types],
            "movement": species.movement.name.lower()}


def _full(state: GameState, registry: DataRegistry, species) -> Dict[str, Any]:
    out = dict(_brief(species))
    out["species_id"] = species.id
    out["name"] = species.name
    out["stats"] = {"hp": species.stats.hp, "atk": species.stats.atk,
                    "arm": species.stats.arm, "mov": species.stats.mov}
    out["skills"] = list(species.skills)
    return out


def draft_view(state: GameState, registry: DataRegistry, viewer: int) -> Dict[str, Any]:
    slots = []  # type: List[Dict[str, Any]]
    for slot in state.draft.slots:  # type: DraftSlot
        species = registry.species[slot.species_id]
        entry = {"unit_id": slot.unit_id, "is_open": slot.is_open, "owner": slot.owner,
                 "pick_index": slot.pick_index}
        entry.update(_brief(species))
        if slot.is_open or slot.owner == viewer:
            entry.update(_full(state, registry, species))
        else:
            entry["species_id"] = None
            entry["name"] = "暗牌"
        slots.append(entry)
    return {
        "index": state.draft.index,
        "current_player": state.draft.current_player(list(registry.ruleset.draft_order)),
        "order": list(registry.ruleset.draft_order),
        "slots": slots,
        "your_picks": list(state.players[viewer].roster_ids),
        "opponent_picks": list(state.players[1 - viewer].roster_ids),
    }


def deploy_view(state: GameState, registry: DataRegistry, viewer: int) -> Dict[str, Any]:
    rows = registry.ruleset.home_rows(viewer)
    start_tiles = []  # type: List[int]
    for tile in range(TILE_COUNT):
        if tile_y(tile) in rows and registry.terrain[tile] in board.DARK:
            start_tiles.append(tile)
    return {
        "initial_unit_id": state.deploy.initial_unit_ids[viewer],
        "submitted": state.deploy.submissions[viewer] is not None,
        "opponent_submitted": state.deploy.submissions[1 - viewer] is not None,
        "start_tiles": start_tiles,
        "ambush_max_distance": int(registry.ruleset.deploy["ambush_max_distance"]),
    }


def roster_view(state: GameState, registry: DataRegistry, owner: int, viewer: int) -> List[Dict[str, Any]]:
    """某方阵容在观看者眼中的样子。"""
    me = state.players[viewer]
    out = []  # type: List[Dict[str, Any]]
    for slot in state.draft.slots:  # type: DraftSlot
        if slot.owner != owner:
            continue
        species = registry.species[slot.species_id]
        unit = state.units[slot.unit_id]
        record = me.unit_intel.get(slot.unit_id)
        known = slot.is_open or (record is not None and record.species_known)
        entry = {"unit_id": slot.unit_id, "pick_index": slot.pick_index, "is_open": slot.is_open,
                 "token": me.token_by_unit.get(slot.unit_id),
                 "life": "DEFEATED" if unit.is_defeated else "ALIVE"}
        entry.update(_brief(species))
        if known:
            entry["species_id"] = species.id
            entry["name"] = species.name
        else:
            entry["species_id"] = None
            entry["name"] = "暗牌"
        if slot.is_open:
            entry["stats"] = {"hp": species.stats.hp, "atk": species.stats.atk,
                              "arm": species.stats.arm, "mov": species.stats.mov}
            entry["skills"] = list(species.skills)
        out.append(entry)
    return out


def phase_is_setup(state: GameState) -> bool:
    return state.phase in (Phase.DRAFT, Phase.DEPLOY)


__all__ = ["draft_view", "deploy_view", "roster_view", "phase_is_setup", "ContentKind", "IntelLevel"]
