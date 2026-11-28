"""费用计算。唯一入口 ``compute_cost(view, rules, action, ...)``。

预览、校验、扣费三处共用同一次计算的结果（ValidationResult.cost），不可能不一致。
计算只读行动者自己的投影（己方单位、己方强化、己方计数器在投影中是完整的）。

AP = 基础费用 + 疲劳（同一单位本轮已主动行动 ≥ 2 次则 +1），普通行动最低 1 AP；
     被强化降到 0 的行动是"免费主动行动"，每方每轮最多一次。
EP = max(0, 基础 EP + 感电(+1，仅技能) − 减免合计)。
"""

from typing import Any, Dict, Optional

from ..actions import Cost
from ..enums import ActionKind
from ..data.registry import DataRegistry

#: 归属单位、计入疲劳的行动
FATIGUE_KINDS = frozenset((
    ActionKind.MOVE, ActionKind.SCOUT, ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE,
    ActionKind.AWAKEN, ActionKind.BASIC_ATTACK, ActionKind.SKILL, ActionKind.CHARGE,
    ActionKind.EVOLVE, ActionKind.UNEQUIP_EVIOLITE, ActionKind.SPECIALIZE, ActionKind.CLAIM,
    ActionKind.GUARD, ActionKind.DISCARD_FOR_ENERGY, ActionKind.LEARN,
))
#: 不归属单位、不计疲劳的行动（卡牌是否归属单位由卡牌种类决定，见校验器）
PLAYER_KINDS = frozenset((ActionKind.DRAW, ActionKind.LINK, ActionKind.DECLARE, ActionKind.END,
                          ActionKind.EMERGENCY_WAKE, ActionKind.CHOOSE))


def owns_augment(view: Dict[str, Any], augment_id: str) -> bool:
    return augment_id in view["you"]["augments"]


def augment_fresh(view: Dict[str, Any], augment_id: str) -> bool:
    """该强化已拥有，且本轮尚未触发过。"""
    return owns_augment(view, augment_id) and int(view["you"]["augment_state"].get(augment_id, 0)) == 0


def compute_cost(view: Dict[str, Any], rules: DataRegistry, action_kind: ActionKind,
                 unit: Optional[Dict[str, Any]] = None,
                 skill: Optional[Dict[str, Any]] = None,
                 counted: Optional[bool] = None,
                 card: Optional[Dict[str, Any]] = None) -> Cost:
    rs = rules.ruleset
    cost = Cost()
    is_skill = action_kind == ActionKind.SKILL
    if is_skill:
        cost.base_ap = int(skill["ap"]) if skill is not None else 0     # 技能费用写在技能数据里
    elif card is not None:
        cost.base_ap = int(card["ap"])                                  # 卡牌费用写在卡牌数据里
    elif rs.has_cost(action_kind):
        cost.base_ap = rs.cost(action_kind)
    if counted is None:
        counted = action_kind in FATIGUE_KINDS
    cost.counts_fatigue = counted
    you = view["you"]
    if counted and unit is not None:
        if int(unit["active_actions"]) >= rs.fatigue_free and not _monarch_exempt(view, unit, rs.fatigue_free):
            cost.fatigue_ap = rs.fatigue_extra
            cost.notes.append("疲劳 +%d AP" % cost.fatigue_ap)
    cost.ap = cost.base_ap + cost.fatigue_ap
    if action_kind == ActionKind.SCOUT and augment_fresh(view, "sixth_sense") and not you["free_action_used"]:
        cost.ap = 0
        cost.is_free = True
        cost.notes.append("第六感：本次侦察免费")
    if cost.ap < 1 and not cost.is_free and action_kind != ActionKind.CHOOSE:
        cost.ap = 1                       # 普通行动最低 1 AP；选择本身不收费
    base_ep = int(skill["ep"]) if (is_skill and skill is not None) else 0
    if is_skill:
        if unit is not None and augment_fresh(view, "little_giant") and int(unit["stage"]) == 0:
            cost.ep_discounts.append("little_giant")
        if skill is not None and augment_fresh(view, "energy_surge") and bool(skill["is_damage"]):
            cost.ep_discounts.append("energy_surge")
        ep = base_ep - len(cost.ep_discounts)
        if any(s["kind"] == "electrified" for s in unit["statuses"]):
            ep += 1
            cost.notes.append("感电：EP +1")
        cost.ep = max(0, ep)
    return cost


def _monarch_exempt(view: Dict[str, Any], unit: Dict[str, Any], free: int) -> bool:
    """孤高王者：指定单位的本轮第 free+1 次（默认第三次）主动行动不加疲劳。"""
    return int(unit["active_actions"]) == free and unit["id"] in view["you"]["augment_targets"].get(
        "lone_monarch", [])
