"""全知视图：把真值完整投影出来，不做任何过滤。

它**不是** PlayerView：不能发给任何一侧的玩家或 AI，也不能用来做校验。只有两处用它——
对局结束后的结算屏（`RulesEngine.spectator_view()`，未结束时拒绝提供），以及已结束对局的
全知回放（回放服务先校验整份回放能走到终局，再逐步调用 ``build_spectator_view``）。

字段尽量沿用 PlayerView 的名字与形状，界面可以复用同一套绘制；不同的地方：
- ``meta.viewer`` 为 None、``meta.omniscient`` 为 True
- ``players`` 是双方各自的完整 ``you``（手牌、碎片、情报持有量、统计……）
- ``tiles[*].occupant`` 一律是真实单位 ID；``content`` 是格里的真实内容
- ``units[*]`` 带 ``owner``，位置永远是真的（包括拥有者尚未定位的休眠伙伴）
"""

import dataclasses
from typing import Any, Dict, List, Optional

from ..constants import TILE_COUNT
from ..data.registry import DataRegistry
from ..enums import ContentKind, FieldKind, IntelLevel, Phase, UnitLife
from ..model_game import GameState
from .projection import _meta, _result, _you
from .projection_units import own_unit_view


def tile_truth(state: GameState, tile: int) -> Dict[str, Any]:
    content = state.tiles[tile]
    field = None
    if content.field != FieldKind.NONE:
        field = {"kind": content.field.name.lower(), "owner": content.field_owner,
                 "remaining": content.field_remaining}
    info = {"id": tile, "terrain": content.terrain.name.lower(), "cleared": content.cleared,
            "cleared_by": content.cleared_by, "claim_owner": content.claim_owner, "field": field,
            "occupant": content.occupant_id, "content": None}  # type: Dict[str, Any]
    kind = content.content_kind
    if kind != ContentKind.NONE:
        truth = {"kind": kind.name.lower()}
        if kind == ContentKind.ITEM:
            truth["item"] = state.card_defs.get(content.content_payload)
        elif kind == ContentKind.DORMANT_UNIT:
            truth["unit"] = content.content_payload
        info["content"] = truth
    return info


def _roster(state: GameState, registry: DataRegistry, owner: int) -> List[Dict[str, Any]]:
    out = []  # type: List[Dict[str, Any]]
    for slot in state.draft.slots:
        if slot.owner != owner:
            continue
        species = registry.species[slot.species_id]
        out.append({"unit_id": slot.unit_id, "pick_index": slot.pick_index, "is_open": slot.is_open,
                    "species_id": species.id, "name": species.name,
                    "types": [t.name.lower() for t in species.types],
                    "role": species.role.name.lower(),
                    "life": state.units[slot.unit_id].life.name})
    return out


def _augments(state: GameState, registry: DataRegistry, player) -> List[Dict[str, Any]]:
    return [{"id": augment_id, "name": registry.augments[augment_id].name,
             "tier": registry.augments[augment_id].tier, "desc": registry.augments[augment_id].desc}
            for augment_id in player.augments]


def _draft(state: GameState, registry: DataRegistry) -> Optional[Dict[str, Any]]:
    if state.phase != Phase.DRAFT:
        return None
    slots = [{"unit_id": slot.unit_id, "species_id": slot.species_id, "is_open": slot.is_open,
              "owner": slot.owner, "pick_index": slot.pick_index,
              "name": registry.species[slot.species_id].name} for slot in state.draft.slots]
    return {"index": state.draft.index,
            "current_player": state.draft.current_player(list(registry.ruleset.draft_order)),
            "order": list(registry.ruleset.draft_order), "slots": slots}


def _deploy(state: GameState, registry: DataRegistry) -> Optional[Dict[str, Any]]:
    if state.phase != Phase.DEPLOY:
        return None
    submissions = []
    for sub in state.deploy.submissions:
        if sub is None:
            submissions.append(None)
        else:
            submissions.append({"initial_unit_id": sub.initial_unit_id, "initial_tile": sub.initial_tile,
                                "ambush_unit_id": sub.ambush_unit_id, "ambush_tile": sub.ambush_tile})
    return {"initial_unit_ids": list(state.deploy.initial_unit_ids), "submissions": submissions,
            "layout_done": state.deploy.layout_done}


def _augment_choice(state: GameState, registry: DataRegistry) -> Optional[Dict[str, Any]]:
    choice = state.augment
    if choice is None:
        return None
    def describe(augment_id: str) -> Dict[str, Any]:
        augment = registry.augments[augment_id]
        return {"id": augment.id, "name": augment.name, "desc": augment.desc}

    return {"tier": choice.tier,
            "candidates": [[describe(a) for a in choice.candidates[player]] for player in range(2)],
            "chosen": [None if mine is None else dict(mine) for mine in choice.chosen]}


def build_spectator_view(state: GameState, registry: DataRegistry) -> Dict[str, Any]:
    """全知视图。调用方负责保证"现在是允许全知的时刻"。"""
    meta = _meta(state, registry, 0)
    meta["viewer"] = None
    meta["omniscient"] = True
    meta["intercept_enabled"] = [bool(flag) for flag in state.intercept_enabled]
    players = []
    for player in state.players:
        entry = _you(state, registry, player)
        entry["rp_floor"] = player.rp_floor
        entry["augment_details"] = _augments(state, registry, player)
        entry["roster"] = _roster(state, registry, player.id)
        entry["stats"] = dataclasses.asdict(player.stats)
        entry["intel"] = {
            "tiles": len([1 for record in player.tile_intel.values() if record.level > IntelLevel.L0]),
            "identified": len([1 for record in player.tile_intel.values() if record.level >= IntelLevel.L2]),
        }
        players.append(entry)
    units = []
    for unit in state.units:
        entry = own_unit_view(state, registry, unit)
        entry["owner"] = unit.owner
        entry["position"] = unit.position if unit.life != UnitLife.DEFEATED else None
        units.append(entry)
    pending = state.pending_choice
    return {
        "meta": meta,
        "players": players,
        "units": units,
        "tiles": [tile_truth(state, tile) for tile in range(TILE_COUNT)],
        "cards": {"deck": [state.card_defs[instance] for instance in state.deck],
                  "discard": [state.card_defs[c] for c in state.discard]},
        "world": {"weather": state.weather.name.lower(), "weather_remaining": state.weather_remaining,
                  "delayed": [{"caster": entry.caster_id, "target": entry.target_unit_id,
                               "tile": entry.target_tile, "skill_id": entry.skill_id,
                               "due_round": entry.due_round} for entry in state.delayed]},
        "draft": _draft(state, registry), "deploy": _deploy(state, registry),
        "augment": _augment_choice(state, registry),
        "pending": None if pending is None else {"kind": pending.kind, "decider": pending.decider,
                                                  "context": pending.context},
        "log": [{"revision": entry.revision, "round": entry.round, "text": entry.text}
                for entry in state.log],
        "result": _result(state) if state.phase == Phase.FINISHED else None,
    }
