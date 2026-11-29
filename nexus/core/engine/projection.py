"""投影：把真值状态变成某个玩家的 PlayerView。

这是**纯函数**，只读取：
- GameState 中公共的部分（地形、公开清理状态、场地、控制、轮次、双方 AP/CP、宣言、击倒数……）
- 该玩家自己的私有字段（手牌、碎片、情报、令牌……）

绝不读取对手的私有字段，也绝不读取"该玩家尚未获知的格内容"。
输出只含基础类型、dict、list，可直接 json.dumps；T09 比较的就是这个序列化结果。
"""

from typing import Any, Dict, List, Optional

from ..constants import TILE_COUNT
from ..data.registry import DataRegistry
from ..enums import Phase
from ..model_game import GameState, PlayerState
from .projection_setup import deploy_view, draft_view, roster_view
from .projection_units import enemy_unit_view, own_unit_view, tile_view


def _declaration(declaration) -> Dict[str, Any]:
    if declaration is None:
        return None
    return {"route": declaration.route.name.lower(), "declared_round": declaration.declared_round,
            "target_unit_id": declaration.target_unit_id,
            "required_tile_id": declaration.required_tile_id}


def _augment(state: GameState, registry: DataRegistry, me: PlayerState) -> Optional[Dict[str, Any]]:
    """强化三选一（只在 AUGMENT_CHOICE 阶段存在）：只输出**自己**的候选与选择。

    对手的候选永远不会出现在这里；他是否已经选过只以一个布尔值出现。
    """
    choice = state.augment
    if choice is None:
        return None
    mine = choice.chosen[me.id]
    candidates = []
    for augment_id in choice.candidates[me.id]:
        augment = registry.augments[augment_id]
        candidates.append({"id": augment.id, "name": augment.name, "tier": augment.tier,
                           "designate": augment.designate, "desc": augment.desc})
    return {
        "tier": choice.tier,
        "candidates": candidates,
        "chosen": None if mine is None else {"id": mine["id"], "units": list(mine["units"])},
        "opponent_chosen": choice.chosen[1 - me.id] is not None,
    }


def _meta(state: GameState, registry: DataRegistry, viewer: int) -> Dict[str, Any]:
    rules = registry.ruleset
    pending = state.pending_choice
    return {
        "viewer": viewer, "revision": state.revision, "phase": state.phase.name,
        "round": state.round, "priority_player": state.priority_player,
        "active_player": state.active_player,
        "draft_player": state.draft.current_player(list(rules.draft_order))
        if state.phase == Phase.DRAFT else None,
        "decider": pending.decider if pending is not None else None,
        "intercept_enabled": state.intercept_enabled[viewer],
        "ruleset_hash": registry.ruleset_hash,
        "vision_range": rules.vision_range, "scout_range": rules.scout_range,
        "max_extra_ap": rules.max_extra_ap, "hand_limit": rules.hand_limit,
    }


def _you(state: GameState, registry: DataRegistry, me: PlayerState) -> Dict[str, Any]:
    hand = []
    for instance in sorted(me.hand):
        card = registry.cards[state.card_defs[instance]]
        hand.append({"instance": instance, "id": card.id, "name": card.name,
                     "ap": card.ap, "kind": card.kind.name.lower(), "desc": card.desc})
    fusion = None
    if me.fusion is not None:
        fusion = {"link_id": me.fusion.link_id, "name": registry.fusions[me.fusion.link_id].name,
                  "unit_a": me.fusion.unit_a, "unit_b": me.fusion.unit_b}
    return {
        "id": me.id, "ap": me.ap, "extra_ap_used": me.extra_ap_used, "ended": me.ended,
        "hand": hand, "fragments": me.fragments, "cp": me.cp,
        "augments": list(me.augments),
        "augment_state": dict((k, int(v)) for k, v in sorted(me.augment_state.items())),
        "augment_targets": dict((k, list(v)) for k, v in sorted(me.augment_targets.items())),
        "fusion": fusion, "link_used": me.link_used, "declaration": _declaration(me.declaration),
        "free_action_used": me.free_action_used, "discard_used": me.discard_used,
        "emergency_wake_used": me.emergency_wake_used, "extra_rift_taken": me.extra_rift_taken,
        "found_partners": list(me.found_partners),
        "can_emergency_wake": not me.emergency_wake_used
        and not any(u.is_active for u in state.units if u.owner == me.id)
        and any(u.is_dormant for u in state.units if u.owner == me.id),
    }


def _opponent(state: GameState, registry: DataRegistry, foe: PlayerState, viewer: int) -> Dict[str, Any]:
    return {
        "id": foe.id, "ap": foe.ap, "ended": foe.ended, "hand_count": len(foe.hand),
        "cp": foe.cp, "augment_count": len(foe.augments),
        "declaration": _declaration(foe.declaration),
        "rp_floor": foe.rp_floor,
        "defeated": sum(1 for u in state.units if u.owner == foe.id and u.is_defeated),
        "link_established": foe.fusion is not None,
        # 对手在链接效果首次触发后才知道类型
        "link_id": foe.fusion.link_id if foe.fusion is not None and foe.fusion.last_triggered_round > 0
        else None,
        "roster": roster_view(state, registry, foe.id, viewer),
    }


def _result(state: GameState) -> Dict[str, Any]:
    result = state.result
    return {"outcome": result.outcome.name, "route": result.route.name.lower() if result.route is not None else None,
            "winner": result.winner, "finished_round": result.finished_round,
            "reason": result.reason, "vp": [dict(sorted(v.items())) for v in result.vp]}


def _delayed(state: GameState, viewer: int) -> List[Dict[str, Any]]:
    """与观看者有关的预知未来记录（施法者或目标属于观看者）。己方单位给 ID，敌方单位给令牌。"""
    me = state.players[viewer]
    out = []  # type: List[Dict[str, Any]]
    for entry in state.delayed:
        caster_own = state.units[entry.caster_id].owner == viewer
        target_own = state.units[entry.target_unit_id].owner == viewer
        if not (caster_own or target_own):
            continue
        out.append({
            "caster": entry.caster_id if caster_own else me.token_by_unit.get(entry.caster_id),
            "target": entry.target_unit_id if target_own else me.token_by_unit.get(entry.target_unit_id),
            "target_is_own": target_own, "tile": entry.target_tile,
            "skill_id": entry.skill_id, "due_round": entry.due_round,
        })
    return out


def build_view(state: GameState, registry: DataRegistry, viewer: int) -> Dict[str, Any]:
    me = state.players[viewer]
    foe = state.players[1 - viewer]
    pending = state.pending_choice
    view = {
        "meta": _meta(state, registry, viewer),
        "you": _you(state, registry, me),
        "opponent": _opponent(state, registry, foe, viewer),
        "tiles": [tile_view(state, registry, me, tile) for tile in range(TILE_COUNT)],
        "own_units": [own_unit_view(state, registry, u) for u in state.units if u.owner == viewer],
        "enemy_units": [enemy_unit_view(state, registry, me, record)
                        for _uid, record in sorted(me.unit_intel.items())],
        "cards": {"deck_count": len(state.deck),
                  "discard": [state.card_defs[c] for c in state.discard]},
        "world": {"weather": state.weather.name.lower(),
                  "weather_remaining": state.weather_remaining,
                  "delayed": _delayed(state, viewer)},
        "draft": draft_view(state, registry, viewer) if state.phase == Phase.DRAFT else None,
        "deploy": deploy_view(state, registry, viewer) if state.phase == Phase.DEPLOY else None,
        "augment": _augment(state, registry, me),
        "pending": None if pending is None or pending.decider != viewer
        else {"kind": pending.kind, "context": pending.context},
        "result": _result(state) if state.phase == Phase.FINISHED else None,
    }
    return view
