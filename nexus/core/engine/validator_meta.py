"""玩家层面行动的校验：遗迹共鸣、融合链接、胜利宣言、紧急唤醒，以及各阶段的选择（CHOOSE）。只读 PlayerView。

- 共鸣：可见的相邻激活敌人 → RELIC_CONTESTED。隐藏的敌人校验时看不见，命令被接受后在结算时失败
- 宣言：条件只看公开信息与己方单位；"稳定控制"就是投影里的 claim_owner（不稳定的控制早已被清除）
- 选择：AUGMENT_CHOICE 阶段每方只能选一次、只能从自己的候选里选；待选择阶段只有决策者能提交
"""

from typing import Any, Dict, List, Optional

from ..actions import GameAction, ValidationResult
from ..constants import manhattan, neighbors
from ..data.registry import DataRegistry
from ..enums import ActionKind
from .costs import compute_cost
from .viewutil import own_unit

SKIP = "skip"
UNIT_PREFIX = "unit:"
ROUTES = ("ace", "resonance", "hegemony", "suppression")


def validate_claim(view: Dict[str, Any], unit: Dict[str, Any]):
    """共鸣：返回 (错误码, 预览)。"""
    position = unit["position"]
    tile = view["tiles"][position]
    if tile["terrain"] not in ("relic", "core"):
        return "ILLEGAL_TARGET", {}
    mine = tile["claim_owner"] == view["you"]["id"]
    contribution = tile["terrain"] == "relic" and position not in unit["relic_contributions"]
    if mine and not contribution:
        return "NO_VALID_TARGET", {}              # 已在己方稳定控制之下，该单位在此的贡献也领过了
    for other in neighbors(position):
        beside = view["tiles"][other]
        if beside["occupant"] is not None and beside["own_unit"] is None:
            return "RELIC_CONTESTED", {}          # 可见的相邻激活**敌人**；己方单位站在旁边不算争议
    return None, {"tile": position, "first_claim": not mine, "contribution": contribution}


def _relics(view: Dict[str, Any], rules: DataRegistry, player: int) -> int:
    return sum(1 for tile in rules.ruleset.relic_tiles if view["tiles"][int(tile)]["claim_owner"] == player)


def _declare_problem(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> Optional[str]:
    you = view["you"]
    rs = rules.ruleset
    cfg = rs.victory
    if not (int(rs.declare_min_round) <= int(view["meta"]["round"]) <= int(rs.declare_max_round)):
        return "WRONG_ROUND"
    if you["declaration"] is not None:
        return "ALREADY_DECLARED"                 # 每方同时只能有一个宣言
    route = (action.route or "").lower()
    active = [u for u in view["own_units"] if u["life"] == "ACTIVE"]
    if route == "ace":
        unit = own_unit(view, action.unit_id)
        if unit is None or unit["life"] != "ACTIVE" or unit["position"] is None:
            return "ILLEGAL_TARGET"
        central = int(rs.central_relic_tile)
        if (int(unit["rp"]) < int(cfg["ace"]["rp"]) or len(unit["contributions"]) < int(cfg["ace"]["kinds"])
                or unit["position"] != central or view["tiles"][central]["claim_owner"] != you["id"]):
            return "DECLARE_NOT_READY"
    elif route == "resonance":
        if not (sum(1 for u in active if int(u["rp"]) >= int(cfg["resonance"]["unit_rp"]))
                >= int(cfg["resonance"]["count"])
                and sum(int(u["rp"]) for u in active) >= int(cfg["resonance"]["total_rp"])
                and _relics(view, rules, you["id"]) >= 1):
            return "DECLARE_NOT_READY"
    elif route == "hegemony":
        if not (int(you["cp"]) >= int(cfg["hegemony"]["cp"])
                and _relics(view, rules, you["id"]) >= int(cfg["hegemony"]["relics"])):
            return "DECLARE_NOT_READY"
    elif route == "suppression":
        core = int(rs.core_tiles[1 - you["id"]])
        if not (int(view["opponent"]["defeated"]) >= int(cfg["suppression"]["kills"])
                and view["tiles"][core]["claim_owner"] == you["id"]):
            return "DECLARE_NOT_READY"
    else:
        return "ILLEGAL_TARGET"
    return None


def _tags(unit: Dict[str, Any]):
    """单位当前可用于链接匹配的标签：属性 + 定位（小写）。"""
    return tuple(unit["types"]) + (unit["role"],)


def validate_link(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> Optional[str]:
    you = view["you"]
    if int(view["meta"]["round"]) < int(rules.ruleset.link_start_round):
        return "WRONG_ROUND"
    if you["link_used"]:
        return "ALREADY_USED"                     # 每局一次
    first = own_unit(view, action.unit_id)
    second = own_unit(view, action.target_unit)
    for unit in (first, second):
        if unit is None or unit["life"] != "ACTIVE" or unit["position"] is None:
            return "ILLEGAL_TARGET"
    if first["id"] == second["id"]:  # type: ignore[index]
        return "ILLEGAL_TARGET"
    fusion = rules.fusions.get(action.route or "")
    if fusion is None:
        return "ILLEGAL_TARGET"
    if not fusion.satisfied_by(_tags(first), _tags(second)):  # type: ignore[arg-type]
        return "LINK_REQUIREMENTS"
    if manhattan(first["position"], second["position"]) > int(rules.ruleset.link_range):  # type: ignore[arg-type]
        return "TARGET_OUT_OF_RANGE"
    return None


def validate_player_action(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    """不归属单位、不计疲劳的行动：链接、宣言、紧急唤醒。"""
    kind = action.kind
    if kind == ActionKind.LINK:
        problem = validate_link(view, rules, action)
    elif kind == ActionKind.DECLARE:
        problem = _declare_problem(view, rules, action)
    elif not view["you"]["can_emergency_wake"]:
        problem = "ALREADY_USED" if view["you"]["emergency_wake_used"] else "NO_VALID_TARGET"
    else:
        problem = None
    cost = compute_cost(view, rules, kind)
    if problem:
        return ValidationResult.reject(problem)
    if int(view["you"]["ap"]) < cost.ap:
        return ValidationResult.reject("NOT_ENOUGH_AP")
    return ValidationResult.accept(cost)


# ------------------------------------------------------------------ CHOOSE
def _eligible(view: Dict[str, Any], augment_id: str, rules: DataRegistry) -> List[int]:
    """可以指定给该强化的己方单位：孤高王者任意存活单位，其余（最终共鸣）须激活。"""
    if augment_id == "lone_monarch":
        return [int(u["id"]) for u in view["own_units"] if u["life"] != "DEFEATED"]
    return [int(u["id"]) for u in view["own_units"] if u["life"] == "ACTIVE"]


def _designation(view: Dict[str, Any], rules: DataRegistry, augment_id: str,
                 refs: List[str]) -> ValidationResult:
    need = int(rules.augments[augment_id].designate) if augment_id in rules.augments else -1
    if need < 0:
        return ValidationResult.reject("WRONG_CHOICE")
    eligible = _eligible(view, augment_id, rules)
    if len(refs) != min(need, len(eligible)):
        return ValidationResult.reject("WRONG_CHOICE")
    picked = []
    for ref in refs:
        if not ref.startswith(UNIT_PREFIX) or not ref[len(UNIT_PREFIX):].isdigit():
            return ValidationResult.reject("WRONG_CHOICE")
        picked.append(int(ref[len(UNIT_PREFIX):]))
    if len(set(picked)) != len(picked) or any(uid not in eligible for uid in picked):
        return ValidationResult.reject("WRONG_CHOICE")
    return ValidationResult.accept()


def validate_choose(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    ids = [str(item) for item in action.choice_ids]
    if not ids or len(set(ids)) != len(ids) or action.payload:
        return ValidationResult.reject("WRONG_CHOICE")
    pending = view["pending"]
    if pending is not None:
        if pending["kind"] == "momentum_move":
            ok = (action.route == "momentum" and len(ids) == 1
                  and (ids[0] == SKIP or (ids[0].isdigit() and int(ids[0]) in pending["context"]["options"])))
            return ValidationResult.accept() if ok else ValidationResult.reject("WRONG_CHOICE")
        allowed = set(pending["context"]["candidates"])           # 裂隙：选 1 个或放弃
        route = "rift"
    else:
        choice = view["augment"]
        if choice is None or choice["chosen"] is not None:         # 还没轮到，或已经选过
            return ValidationResult.reject("WRONG_PHASE")
        allowed = set(c["id"] for c in choice["candidates"])
        route = "augment"
    if action.route != route:
        return ValidationResult.reject("WRONG_CHOICE")
    if ids == [SKIP]:
        return ValidationResult.accept() if route == "rift" else ValidationResult.reject("WRONG_CHOICE")
    return _designation(view, rules, ids[0], ids[1:]) if ids[0] in allowed \
        else ValidationResult.reject("WRONG_CHOICE")
