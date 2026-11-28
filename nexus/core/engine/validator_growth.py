"""培养类行动的校验：进化、解除辉石、专精、学习机。只读 PlayerView。

技能槽规则（规则书 §6）：基础 3 个、进化后 4 个。新技能必进槽；槽满时命令须在 choice_ids 里
给出 ``replace:<旧技能ID>``——被替换者不能是进化专属技能，替换后必须至少保留一个伤害技能。
进化按**进化后**的阶段计算槽位（基础形态学满 3 个技能后进化，新专属技能正好落进第 4 格）。
"""

from typing import Any, Dict, List, Optional, Tuple

from ..actions import Cost, GameAction
from ..data.registry import DataRegistry
from ..systems import develop
from .costs import compute_cost
from .viewutil import tile_passable

REPLACE_PREFIX = "replace:"


def hand_card(view: Dict[str, Any], instance: Optional[int]) -> Optional[Dict[str, Any]]:
    """行动者手里的一张牌（按实例 ID）；不在手里则 None。"""
    if instance is None:
        return None
    for card in view["you"]["hand"]:
        if card["instance"] == instance:
            return card
    return None


def slot_plan(unit: Dict[str, Any], new_skill_id: str, new_is_damage: bool, choice_ids: List[str],
              slots: int) -> Tuple[Optional[str], Optional[str]]:
    """新技能怎么进槽。返回 (错误码, 要被替换掉的旧技能 ID)。"""
    if any(skill["id"] == new_skill_id for skill in unit["skills"]):
        return "ALREADY_KNOWN", None
    replaces = [item[len(REPLACE_PREFIX):] for item in choice_ids if item.startswith(REPLACE_PREFIX)]
    if len(replaces) > 1:
        return "ILLEGAL_CHOICE", None
    if not replaces:
        return ("SKILL_SLOTS_FULL", None) if len(unit["skills"]) >= slots else (None, None)
    old_id = replaces[0]
    for skill in unit["skills"]:
        if skill["id"] != old_id:
            continue
        if skill["exclusive"]:
            return "EXCLUSIVE_SKILL", None
        keeps_damage = new_is_damage or any(s["is_damage"] for s in unit["skills"] if s["id"] != old_id)
        return (None, old_id) if keeps_damage else ("NO_DAMAGE_SKILL", None)
    return "SKILL_NOT_KNOWN", None


def _evolution(rules: DataRegistry, unit: Dict[str, Any], route: Optional[str]):
    for option in rules.species[unit["species_id"]].evolutions:
        if option.to == route:
            return option
    return None


def validate_evolve(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], action: GameAction
                    ) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    cost = compute_cost(view, rules, action.kind, unit)
    if unit["eviolite"]:
        return "EVIOLITE_EQUIPPED", cost, {}
    if int(unit["eviolite_removed_round"]) == int(view["meta"]["round"]):
        return "EVIOLITE_JUST_REMOVED", cost, {}         # 解除当轮不能进化
    evolution = _evolution(rules, unit, action.route)
    if evolution is None:
        return "ILLEGAL_TARGET", cost, {}
    if int(unit["xp"]) < int(evolution.xp_cost):
        return "NOT_ENOUGH_XP", cost, {}
    card = hand_card(view, action.card_instance_id)
    if action.card_instance_id is not None:
        if card is None or card["kind"] != "stone":      # 进化石：必须是手里的一张进化石
            return "CARD_NOT_IN_HAND", cost, {}
    elif int(view["you"]["fragments"]) < int(evolution.fragment_cost):
        return "NOT_ENOUGH_FRAGMENTS", cost, {}
    position = unit["position"]
    if evolution.movement_override is not None and position is not None:   # 新的移动类型下当前位置须仍合法
        moved = dict(unit, movement=evolution.movement_override.name.lower())
        if not tile_passable(moved, view["tiles"][position]):
            return "ILLEGAL_POSITION", cost, {}
    problem, replace = slot_plan(unit, evolution.new_skill, rules.skills[evolution.new_skill].is_damage,
                                 action.choice_ids, develop.slots_for(int(unit["stage"]) + 1, rules.ruleset.growth))
    if problem:
        return problem, cost, {}
    return None, cost, {"to": evolution.to, "xp_cost": int(evolution.xp_cost),
                        "paid_by": "card" if action.card_instance_id is not None else "fragments",
                        "replaced": replace}


def validate_unequip(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], action: GameAction
                     ) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    cost = compute_cost(view, rules, action.kind, unit)
    if not unit["eviolite"]:
        return "NOT_EQUIPPED", cost, {}
    return None, cost, {"hp_delta": -int(rules.ruleset.growth["eviolite_hp_delta"])}


def validate_specialize(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], action: GameAction
                        ) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    cost = compute_cost(view, rules, action.kind, unit)
    growth = rules.ruleset.growth
    if action.route not in ("atk", "arm", "ep"):
        return "ILLEGAL_TARGET", cost, {}
    if unit["specialized"]:
        return "ALREADY_SPECIALIZED", cost, {}
    if int(unit["xp"]) < int(growth["specialize_xp"]):
        return "NOT_ENOUGH_XP", cost, {}
    if int(view["you"]["fragments"]) < int(growth["specialize_fragments"]):
        return "NOT_ENOUGH_FRAGMENTS", cost, {}
    return None, cost, {"specialization": action.route}


def validate_learn(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], action: GameAction
                   ) -> Tuple[Optional[str], Optional[Cost], Dict[str, Any]]:
    cost = compute_cost(view, rules, action.kind, unit)
    card = hand_card(view, action.card_instance_id)
    if card is None or card["kind"] != "tm":             # 学习机：必须是手里的一张学习机
        return "CARD_NOT_IN_HAND", cost, {}
    skill_id = rules.cards[card["id"]].teach  # type: ignore[index]
    problem, replace = slot_plan(unit, skill_id, rules.skills[skill_id].is_damage, action.choice_ids,
                                 int(unit["skill_slots"]))
    if problem:
        return problem, cost, {}
    return None, cost, {"skill_id": skill_id, "replaced": replace}
