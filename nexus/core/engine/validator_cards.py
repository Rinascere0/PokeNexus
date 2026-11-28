"""卡牌类行动的校验：使用卡牌、弃牌转换。只读 PlayerView。

- 进化石走 EVOLVE、学习机走 LEARN：直接用 PLAY_CARD 会被拒绝并指明该用哪个行动
- 卡面指定单位的卡牌由该单位承担疲劳；天气卡不归属单位
- "无有效目标"的卡牌（满血用伤药、满 EP 用饮料、已装备辉石……）校验即拒，不消耗
- 正因为卡牌算作指定单位的主动行动，它必须是能主动行动的激活单位（休眠伙伴、睡眠中都不行，R-40）
"""

from typing import Any, Dict, Optional, Tuple

from ..actions import Cost, GameAction, ValidationResult
from ..constants import manhattan
from ..data.registry import DataRegistry
from ..enums import CardKind
from .costs import compute_cost
from .validator_growth import hand_card
from .viewutil import own_unit, scout_target_problem


def _unit_problem(unit: Optional[Dict[str, Any]], definition) -> Optional[str]:
    """卡面指定的单位是否合法、是否确有需要（没有需要的返回 NO_VALID_TARGET）。"""
    if unit is None or unit["position"] is None or not unit["can_act"]:
        return "ILLEGAL_TARGET"
    active = unit["life"] == "ACTIVE"
    filter_name = definition.target_filter
    if filter_name == "ally_injured":
        if not active:
            return "ILLEGAL_TARGET"
        return None if int(unit["hp"]) < int(unit["max_hp"]) else "NO_VALID_TARGET"
    if filter_name == "ally_ep_not_full":
        if not active:
            return "ILLEGAL_TARGET"
        return None if int(unit["ep"]) < int(unit["max_ep"]) else "NO_VALID_TARGET"
    if filter_name == "ally_eviolite_ok":
        if not active:
            return "ILLEGAL_TARGET"
        if unit["eviolite"] or not unit["evolves"]:
            return "NO_VALID_TARGET"                  # 已装备，或这个形态不能再进化
    return None                                       # ally_active：烟雾弹、探测仪（能主动行动即可，见上）


def _scout_problem(view: Dict[str, Any], unit: Dict[str, Any], effect: Dict[str, Any],
                   action: GameAction) -> Optional[str]:
    """探测仪：指定该单位相邻的 1 至多 2 个可侦察的格，不得重复。"""
    tiles = [int(t) for t in action.payload.get("scout_tiles", [])]
    if not tiles or len(tiles) > int(effect["max_targets"]) or len(set(tiles)) != len(tiles):
        return "ILLEGAL_TARGET"
    for tile in tiles:
        if manhattan(int(unit["position"]), tile) > int(effect["range"]):
            return "TARGET_OUT_OF_RANGE"
        if scout_target_problem(view, view["tiles"][tile]) is not None:
            return "ALREADY_REVEALED"
    return None


def validate_play_card(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    card = hand_card(view, action.card_instance_id)
    if card is None:
        return ValidationResult.reject("CARD_NOT_IN_HAND")
    definition = rules.cards[card["id"]]
    if definition.kind == CardKind.STONE:
        return ValidationResult.reject("USE_EVOLVE")
    if definition.kind == CardKind.TM:
        return ValidationResult.reject("USE_LEARN")
    unit = own_unit(view, action.unit_id)
    preview = {"card": card["id"]}  # type: Dict[str, Any]
    counted = definition.kind != CardKind.WEATHER
    if not counted:
        if unit is not None:
            return ValidationResult.reject("ILLEGAL_TARGET")  # 天气卡不归属单位
    else:
        problem = _unit_problem(unit, definition)
        if problem:
            return ValidationResult.reject(problem)
        for effect in definition.effects:
            if effect["op"] == "scout":
                if unit["life"] != "ACTIVE":  # type: ignore[index]
                    return ValidationResult.reject("ILLEGAL_TARGET")
                problem = _scout_problem(view, unit, effect, action)  # type: ignore[arg-type]
                if problem:
                    return ValidationResult.reject(problem)
                preview["scout_tiles"] = [int(t) for t in action.payload.get("scout_tiles", [])]
        preview["unit_id"] = action.unit_id
    cost = compute_cost(view, rules, action.kind, unit, counted=counted, card=card)
    if int(view["you"]["ap"]) < cost.ap:
        return ValidationResult.reject("NOT_ENOUGH_AP")
    return ValidationResult.accept(cost, preview)


def validate_discard_for_energy(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any],
                                action: GameAction) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    cost = compute_cost(view, rules, action.kind, unit)
    if view["you"]["discard_used"]:
        return "ALREADY_USED_THIS_ROUND", cost, {}
    if hand_card(view, action.card_instance_id) is None:
        return "CARD_NOT_IN_HAND", cost, {}
    if int(unit["ep"]) >= int(unit["max_ep"]):
        return "NO_VALID_TARGET", cost, {}
    return None, cost, {"card_instance": action.card_instance_id,
                        "ep_gain": int(rules.ruleset.ep_discard_convert)}
