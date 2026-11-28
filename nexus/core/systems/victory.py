"""胜利（规则书 §1.1；设计 04C §5.2–5.3）：宣言、维持、全灭、到期仪式、终局评分。

- 四条路线在第 1–11 轮用 DECLARE 宣言，条件按真值即时检查；宣言及目标对双方公开
- 之后**事务内任一时刻**维持条件失败即取消：stability.settle 在每次位置、生命、激活状态、
  控制变化之后调用 cancel_broken。取消后不能自动恢复，可以再次宣言
- 第 R 轮的宣言维持到第 R+1 轮轮末仍有效即完成。只有一方完成则直接获胜；
  双方同一轮末完成则比较终局分
- 全灭不需要宣言：对方全部单位（含休眠）被击倒立即获胜；双方同时全灭为平局，且优先于仪式
"""

from typing import Dict, List, Optional

from ..enums import PartnerKind, Terrain, VictoryRoute
from ..events import Ev
from ..model_game import Declaration, GameState
from . import control, intel

ROUTE_NAMES = ("ace", "resonance", "hegemony", "suppression")


def living_units(state: GameState, player: int) -> List:
    return [u for u in state.units if u.owner == player and not u.is_defeated]


def annihilated(state: GameState, player: int) -> bool:
    """全灭：包括休眠在内的全部单位都被击倒。没有激活单位不算全灭；还没有单位（选秀中）也不算。"""
    units = [u for u in state.units if u.owner == player]
    return bool(units) and all(u.is_defeated for u in units)


def ace_ready(state: GameState, rules, player: int, unit_id: Optional[int]) -> bool:
    cfg = rules.victory["ace"]
    if unit_id is None:
        return False
    unit = state.units[unit_id]
    if unit.owner != player or not unit.is_active or unit.position is None:
        return False
    if unit.rp < int(cfg["rp"]) or unit.contribution_count() < int(cfg["kinds"]):
        return False
    tile = int(rules.central_relic_tile)
    return unit.position == tile and state.tiles[tile].claim_owner == player


def resonance_ready(state: GameState, rules, player: int) -> bool:
    cfg = rules.victory["resonance"]
    units = state.active_units(player)
    return (sum(1 for u in units if u.rp >= int(cfg["unit_rp"])) >= int(cfg["count"])
            and sum(u.rp for u in units) >= int(cfg["total_rp"])
            and len(control.stable_tiles(state, player, (Terrain.RELIC,))) >= 1)


def hegemony_ready(state: GameState, rules, player: int) -> bool:
    cfg = rules.victory["hegemony"]
    return (state.players[player].cp >= int(cfg["cp"])
            and len(control.stable_tiles(state, player, (Terrain.RELIC,))) >= int(cfg["relics"]))


def suppression_ready(state: GameState, rules, player: int) -> bool:
    return (state.defeated_count(1 - player) >= int(rules.victory["suppression"]["kills"])
            and control.is_stable(state, int(rules.core_tiles[1 - player])))


def maintenance_holds(state: GameState, rules, player: int) -> bool:
    """该玩家现有宣言的维持条件此刻是否成立（没有宣言时恒成立）。"""
    declaration = state.players[player].declaration
    if declaration is None:
        return True
    route = declaration.route
    if route == VictoryRoute.ACE:
        unit = state.units[declaration.target_unit_id]  # type: ignore[arg-type]
        return (unit.is_active and unit.position == declaration.required_tile_id
                and control.is_stable(state, int(declaration.required_tile_id)))
    if route == VictoryRoute.RESONANCE:
        return resonance_ready(state, rules, player)
    if route == VictoryRoute.HEGEMONY:
        return len(control.stable_tiles(state, player, (Terrain.RELIC,))) >= int(
            rules.victory["hegemony"]["relics"])
    return control.is_stable(state, int(rules.core_tiles[1 - player]))       # 战场压制


def declare(ctx, route: VictoryRoute, unit_id: Optional[int]) -> None:
    state = ctx.state
    rules = ctx.registry.ruleset
    central = int(rules.central_relic_tile)
    ctx.player().declaration = Declaration(
        route=route, declared_round=state.round, target_unit_id=unit_id,
        required_tile_id=central if route == VictoryRoute.ACE else None)
    if unit_id is not None:                    # 宣言及目标对双方公开：对手得知王牌的身份与位置
        unit = state.units[unit_id]
        foe = state.players[1 - ctx.actor]
        intel.reveal_identity(state, foe.id, unit)
        foe.unit_intel[unit.id].last_position = unit.position
    ctx.emit(Ev.DECLARATION_MADE, player=ctx.actor, route=route.name.lower(), round=state.round,
             target_unit_id=unit_id, required_tile_id=central if route == VictoryRoute.ACE else None)


def cancel_broken(ctx) -> None:
    """取消失效的宣言。每次可能破坏维持条件的变化之后调用。"""
    state = ctx.state
    rules = ctx.registry.ruleset
    for player in state.players:
        declaration = player.declaration
        if declaration is not None and not maintenance_holds(state, rules, player.id):
            player.declaration = None
            ctx.emit(Ev.DECLARATION_CANCELLED, player=player.id, route=declaration.route.name.lower())


def score(state: GameState, rules, player: int) -> Dict[str, int]:
    """终局分拆分（最后一项 total 是合计）。"""
    vp = rules.vp
    units = state.active_units(player)
    relics = control.stable_tiles(state, player, (Terrain.RELIC,))
    counted = (PartnerKind.REGIONAL, PartnerKind.CENTRAL)       # 找到的失散伙伴（区域 + 中央）
    found = sum(1 for uid in state.players[player].found_partners if state.units[uid].partner_kind in counted)
    parts = {
        "ko": state.defeated_count(1 - player) * int(vp["ko"]),
        "relic": len(relics) * int(vp["relic"]),
        "unit_rp3": sum(1 for u in units if u.rp >= 3) * int(vp["unit_rp3"]),
        "partner_found": found * int(vp["partner_found"]),
        "ace_bonus": int(vp["ace_bonus"]) if any(u.rp >= int(rules.victory["ace"]["rp"]) for u in units) else 0,
        "enemy_core": int(vp["enemy_core"]) if control.is_stable(state, int(rules.core_tiles[1 - player])) else 0,
    }
    parts["total"] = sum(parts.values())
    return parts
