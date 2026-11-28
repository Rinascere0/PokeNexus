"""战斗行动的校验：强袭与技能的目标合法性。只读 PlayerView。

- 强袭可以对任意相邻格（包括未知暗格），但不能是己方单位所在的格
- 技能默认只能指向已揭示的敌方单位或合法区域；直线技能可以指向未知格
- 对未知目标不做任何"里面有什么"的判断——那只有执行时才知道
"""

from typing import Any, Dict, Optional, Tuple

from ..actions import Cost, GameAction
from ..constants import manhattan, neighbors, tile_x, tile_y
from ..data.registry import DataRegistry
from ..systems.targeting import line_direction
from .costs import compute_cost
from .viewutil import enemy_unit, own_unit, scout_target_problem


def targetable_enemy_at(view: Dict[str, Any], tile: int) -> Optional[Dict[str, Any]]:
    """该格上是否有玩家可以锁定的敌方单位：当前可见的激活单位，或已识别（L2+）的休眠单位。"""
    info = view["tiles"][tile]
    occupant = info["occupant"]
    if occupant is not None and not isinstance(occupant, int):
        return enemy_unit(view, occupant)
    intel = info.get("intel")
    if intel and intel.get("unit_token"):
        return enemy_unit(view, intel["unit_token"])
    return None


def validate_basic_attack(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any],
                          action: GameAction) -> Tuple[Optional[str], Dict[str, Any]]:
    position = unit["position"]
    tile = action.target_tile
    if tile is None or position is None or tile not in neighbors(position):
        return "TARGET_NOT_ADJACENT", {}
    if int(unit["damage_actions"]) >= rules.ruleset.damage_action_limit:
        return "DAMAGE_ACTION_LIMIT", {}
    if view["tiles"][tile]["own_unit"] is not None:
        return "ILLEGAL_TARGET", {}
    if view["tiles"][tile]["terrain"] == "wall":
        return "ILLEGAL_TARGET", {}                 # 岩壁上不可能有单位或内容
    enemy = targetable_enemy_at(view, tile)
    return None, {"tile": tile, "target": enemy["token"] if enemy else None,
                  "known": enemy is not None}


def _ally_problem(view: Dict[str, Any], unit: Dict[str, Any], tile: int, skill: Dict[str, Any],
                  filter_name: str) -> Optional[str]:
    occupant = view["tiles"][tile]["occupant"]
    if not isinstance(occupant, int):
        return "ILLEGAL_TARGET"
    partner = own_unit(view, occupant)
    if partner is None or partner["life"] != "ACTIVE":
        return "ILLEGAL_TARGET"
    if filter_name == "other_ally" and occupant == unit["id"]:
        return "ILLEGAL_TARGET"
    for effect in skill["effects"]:                  # 没有实际效果的目标可以拒绝
        if effect["op"] == "heal" and int(partner["hp"]) >= int(partner["max_hp"]):
            return "NO_VALID_TARGET"
        if effect["op"] == "restore_ep" and int(partner["ep"]) >= int(partner["max_ep"]):
            return "NO_VALID_TARGET"
    return None


def _line_problem(view: Dict[str, Any], unit: Dict[str, Any], tile: int, rng: int) -> Optional[str]:
    position = unit["position"]
    if position is None or tile is None or tile == position:
        return "TARGET_OUT_OF_RANGE"
    direction = line_direction(position, tile)
    if direction is None:
        return "TARGET_OUT_OF_RANGE"                 # 不在同一行或同一列
    distance = manhattan(position, tile)
    if distance > rng:
        return "TARGET_OUT_OF_RANGE"
    dx, dy = tile_x(tile) - tile_x(position), tile_y(tile) - tile_y(position)
    step = (0 if dx == 0 else (1 if dx > 0 else -1), 0 if dy == 0 else (1 if dy > 0 else -1))
    for index in range(1, distance):                 # 公开地形：目标之前有岩壁则打不到
        row = tile_y(position) + step[1] * index
        col = tile_x(position) + step[0] * index
        if view["tiles"][row * 9 + col]["terrain"] == "wall":
            return "TARGET_OUT_OF_RANGE"
    return None


def validate_skill(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], action: GameAction,
                   ) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    skill = None
    for candidate in unit["skills"]:
        if candidate["id"] == action.skill_id:
            skill = candidate
    if skill is None:
        return "SKILL_NOT_KNOWN", None, {}
    cost = compute_cost(view, rules, action.kind, unit, skill)
    rs = rules.ruleset
    position = unit["position"]
    tile = action.target_tile
    if any(s["kind"] == "taunt" for s in unit["statuses"]) and not skill["is_damage"]:
        return "STATUS_BLOCKS_ACTION", cost, {}
    if skill["is_damage"] and int(unit["damage_actions"]) >= rs.damage_action_limit:
        return "DAMAGE_ACTION_LIMIT", cost, {}
    shape = skill["shape"]
    rng = int(skill["range"]) + (1 if shape == "line" and view["tiles"][position]["terrain"] == "high" else 0)
    preview = {"skill_id": skill["id"], "range": rng}  # type: Dict[str, Any]
    if shape == "self":
        scout = None
        for effect in skill["effects"]:
            if effect["op"] == "scout":
                scout = effect
            if effect["op"] == "shield" and int(unit["shield"]) >= rs.shield_cap:
                return "NO_VALID_TARGET", cost, {}
            if effect["op"] == "heal" and int(unit["hp"]) >= int(unit["max_hp"]):
                return "NO_VALID_TARGET", cost, {}
        if scout is not None:
            tiles = [int(t) for t in action.payload.get("scout_tiles", [])]
            if not tiles or len(tiles) > int(scout["max_targets"]) or len(set(tiles)) != len(tiles):
                return "ILLEGAL_TARGET", cost, {}
            for target in tiles:
                if manhattan(position, target) > int(scout["range"]):
                    return "TARGET_OUT_OF_RANGE", cost, {}
                problem = scout_target_problem(view, view["tiles"][target])
                if problem:
                    return problem, cost, {}
            preview["scout_tiles"] = tiles
    elif shape == "melee":
        if tile is None or position is None or tile not in neighbors(position):
            return "TARGET_NOT_ADJACENT", cost, {}
        if targetable_enemy_at(view, tile) is None:
            return "ILLEGAL_TARGET", cost, {}
        preview["tile"] = tile
    elif shape == "line":
        problem = _line_problem(view, unit, tile, rng)  # type: ignore[arg-type]
        if problem:
            return problem, cost, {}
        preview["tile"] = tile
    elif shape in ("blast", "area"):
        preview["tile"] = position
    elif shape == "target":
        if tile is None or position is None or manhattan(position, tile) > rng:
            return "TARGET_OUT_OF_RANGE", cost, {}
        filter_name = skill["target_filter"]
        if filter_name == "enemy" and targetable_enemy_at(view, tile) is None:
            return "ILLEGAL_TARGET", cost, {}
        if filter_name in ("ally", "other_ally"):
            problem = _ally_problem(view, unit, tile, skill, filter_name)
            if problem:
                return problem, cost, {}
        elif filter_name == "tile":                  # 任意格（岩崩）：友军不受伤，空格无事发生
            info = view["tiles"][tile]
            if info["own_unit"] is not None:
                return "ILLEGAL_TARGET", cost, {}
            if info["cleared"] and info["occupant"] is None:
                return "NO_VALID_TARGET", cost, {}
        preview["tile"] = tile
    elif shape == "global":
        target = enemy_unit(view, action.target_unit)
        if target is None or target["defeated"] or not (target["visible"] or target["species_known"]):
            return "ILLEGAL_TARGET", cost, {}
        preview["target"] = target["token"]
    return None, cost, preview
