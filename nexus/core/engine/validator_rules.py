"""按阶段的校验规则：选秀、部署、行动。全部只读 PlayerView。"""

from typing import Any, Dict

from ..actions import GameAction, ValidationResult
from ..constants import manhattan, neighbors
from ..data.registry import DataRegistry
from ..enums import ActionKind
from .costs import compute_cost
from .validator_combat import validate_basic_attack, validate_skill
from .viewutil import check_path, move_budget, own_unit, scout_range, scout_target_problem


def validate_draft(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    if action.kind != ActionKind.DRAFT_PICK:
        return ValidationResult.reject("WRONG_PHASE")
    if action.actor_player != view["meta"]["draft_player"]:
        return ValidationResult.reject("NOT_YOUR_TURN")
    slot_id = action.payload.get("slot")
    slot = None
    for candidate in view["draft"]["slots"]:
        if candidate["unit_id"] == slot_id:
            slot = candidate
    if slot is None:
        return ValidationResult.reject("ILLEGAL_TARGET")
    if slot["owner"] is not None:
        return ValidationResult.reject("ALREADY_TAKEN")
    return ValidationResult.accept()


def validate_deploy(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    if action.kind != ActionKind.DEPLOY:
        return ValidationResult.reject("WRONG_PHASE")
    info = view["deploy"]
    if info is None or info["submitted"]:
        return ValidationResult.reject("ALREADY_SUBMITTED")
    start = action.payload.get("initial_tile")
    ambush_id = action.payload.get("ambush_unit_id")
    ambush_tile = action.payload.get("ambush_tile")
    if start not in info["start_tiles"]:
        return ValidationResult.reject("ILLEGAL_TARGET")
    unit = own_unit(view, ambush_id)
    if unit is None or unit["id"] == info["initial_unit_id"]:
        return ValidationResult.reject("UNIT_NOT_FOUND")
    if ambush_tile not in info["start_tiles"]:
        return ValidationResult.reject("ILLEGAL_TARGET")
    if ambush_tile == start:
        return ValidationResult.reject("TILE_OCCUPIED")
    if manhattan(start, ambush_tile) > int(info["ambush_max_distance"]):
        return ValidationResult.reject("TARGET_OUT_OF_RANGE")
    return ValidationResult.accept()


def _explore_problem(view: Dict[str, Any], unit: Dict[str, Any], tile: Any, origin: Any) -> str:
    """探索目标必须相邻且未清理。返回错误码或空串。"""
    if tile is None or origin is None or tile not in neighbors(origin):
        return "TARGET_NOT_ADJACENT"
    if view["tiles"][tile]["cleared"]:
        return "TILE_NOT_DARK"
    return ""


def validate_action(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    kind = action.kind
    you = view["you"]
    rs = rules.ruleset
    if kind == ActionKind.END:
        return ValidationResult.accept()
    if kind == ActionKind.DRAW:
        cost = compute_cost(view, rules, kind)
        if len(you["hand"]) >= rs.hand_limit:
            return ValidationResult.reject("HAND_FULL")
        if view["cards"]["deck_count"] <= 0:
            return ValidationResult.reject("DECK_EMPTY")
        if you["ap"] < cost.ap:
            return ValidationResult.reject("NOT_ENOUGH_AP")
        return ValidationResult.accept(cost, {"deck_count": view["cards"]["deck_count"]})

    unit = own_unit(view, action.unit_id)
    if unit is None:
        return ValidationResult.reject("UNIT_NOT_FOUND")
    if unit["life"] == "DEFEATED":
        return ValidationResult.reject("UNIT_DEFEATED")
    if unit["life"] == "DORMANT":
        return ValidationResult.reject("UNIT_DORMANT")
    if not unit["can_act"]:
        return ValidationResult.reject("STATUS_BLOCKS_ACTION")
    cost = compute_cost(view, rules, kind, unit)
    position = unit["position"]
    target = action.target_tile
    preview = {}  # type: Dict[str, Any]
    if kind == ActionKind.BASIC_ATTACK:
        problem, preview = validate_basic_attack(view, rules, unit, action)
        if problem:
            return ValidationResult.reject(problem)
    elif kind == ActionKind.SKILL:
        problem, skill_cost, preview = validate_skill(view, rules, unit, action)
        if problem:
            return ValidationResult.reject(problem)
        cost = skill_cost if skill_cost is not None else cost
    elif kind == ActionKind.MOVE:
        if not unit["can_move"]:
            return ValidationResult.reject("STATUS_BLOCKS_ACTION")
        budget = move_budget(view, unit)
        problem = check_path(view, unit, action.path, budget)
        if problem:
            return ValidationResult.reject(problem)
        preview = {"steps": len(action.path), "destination": action.path[-1], "move_budget": budget}
    elif kind == ActionKind.SCOUT:
        if target is None or position is None or manhattan(position, target) > scout_range(view, rules):
            return ValidationResult.reject("TARGET_OUT_OF_RANGE")
        problem = scout_target_problem(view, view["tiles"][target])
        if problem:
            return ValidationResult.reject(problem)
        preview = {"tile": target, "intel": view["tiles"][target].get("intel")}
    elif kind == ActionKind.EXPLORE:
        problem = _explore_problem(view, unit, target, position)
        if problem:
            return ValidationResult.reject(problem)
        preview = {"tile": target, "intel": view["tiles"][target].get("intel")}
    elif kind == ActionKind.MOVE_EXPLORE:
        if not unit["can_move"]:
            return ValidationResult.reject("STATUS_BLOCKS_ACTION")
        budget = move_budget(view, unit)
        problem = check_path(view, unit, action.path, budget)
        if not problem:
            problem = _explore_problem(view, unit, target, action.path[-1])
        if problem:
            return ValidationResult.reject(problem)
        preview = {"steps": len(action.path), "destination": action.path[-1], "tile": target}
    elif kind == ActionKind.AWAKEN:
        if target is None or position is None or target not in neighbors(position):
            return ValidationResult.reject("TARGET_NOT_ADJACENT")
        owner_id = view["tiles"][target]["own_unit"]
        partner = own_unit(view, owner_id)
        if partner is None or partner["life"] != "DORMANT":
            return ValidationResult.reject("ILLEGAL_TARGET")
        preview = {"tile": target, "unit_id": partner["id"]}
    elif kind == ActionKind.CHARGE:
        if int(unit["ep"]) >= int(unit["max_ep"]):
            return ValidationResult.reject("NO_VALID_TARGET")
        preview = {"ep_gain": min(rs.ep_charge, int(unit["max_ep"]) - int(unit["ep"]))}
    elif kind == ActionKind.GUARD:
        if unit["vigilance"]:
            return ValidationResult.reject("ALREADY_USED_THIS_ROUND")
    if you["ap"] < cost.ap:
        return ValidationResult.reject("NOT_ENOUGH_AP")
    if int(unit["ep"]) < cost.ep:
        return ValidationResult.reject("NOT_ENOUGH_EP")
    return ValidationResult.accept(cost, preview)
