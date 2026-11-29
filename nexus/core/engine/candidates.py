"""合法命令枚举：先生成候选，再逐个过 ``validate``。

与单条校验用同一套规则，所以"界面提供的行动"与"引擎接受的行动"不可能不一致。
候选生成只读 PlayerView，不消耗 RNG。结果按稳定键排序。
"""

from typing import Any, Dict, List

from ..actions import CommandOption, Cost, GameAction, ValidationResult
from ..constants import manhattan, neighbors, within
from ..data.registry import DataRegistry
from ..enums import ActionKind, Phase
from ..systems.board import path_to, reachable
from .candidates_choice import choose_candidates
from .candidates_combat import skill_candidates
from .candidates_systems import system_candidates
from .validator import validate
from .viewutil import move_budget, scout_range, scout_target_problem, tile_crossable, tile_enterable


def _sorted_unique(actions: List[GameAction]) -> List[GameAction]:
    seen = set()
    out = []
    for action in actions:
        key = repr(action.to_dict())
        if key not in seen:
            seen.add(key)
            out.append(action)
    return out


def draft_candidates(view: Dict[str, Any], player: int, revision: int) -> List[GameAction]:
    out = []
    for slot in view["draft"]["slots"]:
        if slot["owner"] is None:
            out.append(GameAction(player, revision, ActionKind.DRAFT_PICK, payload={"slot": slot["unit_id"]}))
    return out


def deploy_candidates(view: Dict[str, Any], player: int, revision: int) -> List[GameAction]:
    info = view["deploy"]
    if info is None or info["submitted"]:
        return []
    others = [u["id"] for u in view["own_units"] if u["id"] != info["initial_unit_id"]]
    out = []
    for start in info["start_tiles"]:
        for unit_id in others:
            for tile in info["start_tiles"]:
                if tile != start and manhattan(start, tile) <= int(info["ambush_max_distance"]):
                    out.append(GameAction(player, revision, ActionKind.DEPLOY,
                                          payload={"initial_tile": start, "ambush_unit_id": unit_id,
                                                   "ambush_tile": tile}))
    return out


def action_candidates(view: Dict[str, Any], rules: DataRegistry, player: int, revision: int
                      ) -> List[GameAction]:
    you = view["you"]
    out = []  # type: List[GameAction]
    if you["ended"]:
        return out
    out.append(GameAction(player, revision, ActionKind.END))
    if len(you["hand"]) < rules.ruleset.hand_limit and view["cards"]["deck_count"] > 0:
        out.append(GameAction(player, revision, ActionKind.DRAW))
    for unit in view["own_units"]:
        if unit["life"] != "ACTIVE" or not unit["can_act"]:
            continue
        uid = int(unit["id"])
        position = unit["position"]
        if unit["can_move"]:
            budget = move_budget(view, unit)
            tiles = view["tiles"]
            parents = reachable(position, budget,
                                lambda t: tile_crossable(unit, tiles[t]),
                                lambda t: tile_enterable(unit, tiles[t]) is None)
            # 可经过 ≠ 可停留（例如飞行单位眼里的岩壁）：终点必须能停留
            stops = [t for t in sorted(parents) if tile_enterable(unit, tiles[t]) is None]
            for tile in stops:
                out.append(GameAction(player, revision, ActionKind.MOVE, unit_id=uid,
                                      path=path_to(parents, tile)))
            for base in [position] + stops:
                for tile in neighbors(base):
                    if not tiles[tile]["cleared"]:
                        kind = ActionKind.EXPLORE if base == position else ActionKind.MOVE_EXPLORE
                        action = GameAction(player, revision, kind, unit_id=uid, target_tile=tile)
                        if base != position:
                            action.path = path_to(parents, base)
                        out.append(action)
        for tile in within(position, scout_range(view, rules)):
            if scout_target_problem(view, view["tiles"][tile]) is None:
                out.append(GameAction(player, revision, ActionKind.SCOUT, unit_id=uid, target_tile=tile))
        for tile in neighbors(position):
            partner_id = view["tiles"][tile]["own_unit"]
            for partner in view["own_units"]:
                if partner["id"] == partner_id and partner["life"] == "DORMANT":
                    out.append(GameAction(player, revision, ActionKind.AWAKEN, unit_id=uid, target_tile=tile))
        if int(unit["ep"]) < int(unit["max_ep"]):
            out.append(GameAction(player, revision, ActionKind.CHARGE, unit_id=uid))
        if not unit["vigilance"]:
            out.append(GameAction(player, revision, ActionKind.GUARD, unit_id=uid))
        # 战斗：强袭与技能（候选一律再过一遍 validate）
        for tile in neighbors(position):
            if view["tiles"][tile]["own_unit"] is None:
                out.append(GameAction(player, revision, ActionKind.BASIC_ATTACK, unit_id=uid, target_tile=tile))
        for skill in unit["skills"]:
            out.extend(skill_candidates(view, unit, skill, player, revision))
    # 卡牌、培养、共鸣、链接、宣言、紧急唤醒
    out.extend(system_candidates(view, rules, player, revision))
    return out


def legal_options(view: Dict[str, Any], rules: DataRegistry) -> List[CommandOption]:
    """当前观看者的全部合法命令及其费用（按稳定键排序）。界面与 AI 只用这个入口。"""
    meta = view["meta"]
    player = int(meta["viewer"])
    revision = int(meta["revision"])
    phase = meta["phase"]
    if phase == Phase.DRAFT.name:
        raw = draft_candidates(view, player, revision)
    elif phase == Phase.DEPLOY.name:
        raw = deploy_candidates(view, player, revision)
    elif phase == Phase.ACTION.name:
        raw = action_candidates(view, rules, player, revision)
    elif phase in (Phase.AUGMENT_CHOICE.name, Phase.PENDING_CHOICE.name):
        raw = choose_candidates(view, rules, player, revision)
    else:
        raw = []
    accepted = [(action, result.cost) for action in _sorted_unique(raw)
                for result in (validate(view, rules, action),) if result.accepted]
    accepted.sort(key=lambda item: item[0].sort_key())
    return [CommandOption(action, cost if cost is not None else Cost()) for action, cost in accepted]


def legal_commands(view: Dict[str, Any], rules: DataRegistry) -> List[GameAction]:
    return [option.action for option in legal_options(view, rules)]


def rejection_codes(view: Dict[str, Any], rules: DataRegistry, actions: List[GameAction]) -> List[ValidationResult]:
    """便于测试：对一组命令逐个校验并返回结果。"""
    return [validate(view, rules, action) for action in actions]
