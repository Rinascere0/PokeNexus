"""卡牌、培养、共鸣、链接、宣言、紧急唤醒的候选命令。每个候选都会再过一遍 ``validate``。

这里只求"不遗漏"：例如槽满时对每个可替换的技能各给一个候选，其中替换后没有伤害技能的
会被 validate 拒绝。探测仪与搜索类技能一样只枚举单格候选（界面由玩家逐格点选）。
"""

from typing import Any, Dict, List

from ..actions import GameAction
from ..constants import manhattan, neighbors
from ..data.registry import DataRegistry
from ..enums import ActionKind, CardKind
from .viewutil import scout_target_problem

REPLACE_PREFIX = "replace:"


def _tags(unit: Dict[str, Any]):
    return tuple(unit["types"]) + (unit["role"],)


def _card_plays(view: Dict[str, Any], rules: DataRegistry, card: Dict[str, Any], player: int,
                revision: int) -> List[GameAction]:
    definition = rules.cards[card["id"]]
    instance = int(card["instance"])
    if definition.kind == CardKind.WEATHER:
        return [GameAction(player, revision, ActionKind.PLAY_CARD, card_instance_id=instance)]
    if definition.kind != CardKind.CONSUMABLE and definition.kind != CardKind.EVIOLITE:
        return []                                     # 进化石走 EVOLVE，学习机走 LEARN
    scouting = any(effect["op"] == "scout" for effect in definition.effects)
    out = []  # type: List[GameAction]
    for unit in view["own_units"]:
        position = unit["position"]
        if position is None or not unit["can_act"]:
            continue                                  # 承担疲劳的单位必须能主动行动
        uid = int(unit["id"])
        if scouting:
            for tile in neighbors(int(position)):
                if scout_target_problem(view, view["tiles"][tile]) is None:
                    out.append(GameAction(player, revision, ActionKind.PLAY_CARD, unit_id=uid,
                                          card_instance_id=instance, payload={"scout_tiles": [tile]}))
        else:
            out.append(GameAction(player, revision, ActionKind.PLAY_CARD, unit_id=uid, card_instance_id=instance))
    return out


def _learns(rules: DataRegistry, card: Dict[str, Any], unit: Dict[str, Any], player: int,
            revision: int) -> List[GameAction]:
    skill_id = rules.cards[card["id"]].teach  # type: ignore[index]
    known = [s["id"] for s in unit["skills"]]
    if skill_id in known:
        return []
    base = GameAction(player, revision, ActionKind.LEARN, unit_id=int(unit["id"]),
                      card_instance_id=int(card["instance"]))
    if len(known) < int(unit["skill_slots"]):
        return [base]
    return [GameAction(player, revision, ActionKind.LEARN, unit_id=int(unit["id"]),
                       card_instance_id=int(card["instance"]), choice_ids=[REPLACE_PREFIX + s["id"]])
            for s in unit["skills"] if not s["exclusive"]]


def _evolves(view: Dict[str, Any], rules: DataRegistry, unit: Dict[str, Any], player: int,
             revision: int) -> List[GameAction]:
    uid = int(unit["id"])
    out = []  # type: List[GameAction]
    if unit["eviolite"] or int(unit["eviolite_removed_round"]) == int(view["meta"]["round"]):
        return out
    stones = [int(c["instance"]) for c in view["you"]["hand"] if c["kind"] == "stone"]
    for evolution in unit["evolves"]:
        if int(unit["xp"]) < int(evolution["xp_cost"]):
            continue
        payments = stones + [None]                    # None = 用碎片支付
        for instance in payments:
            if instance is None and int(view["you"]["fragments"]) < int(evolution["fragment_cost"]):
                continue
            for choice in _replace_options(rules, unit, int(unit["stage"]) + 1):
                out.append(GameAction(player, revision, ActionKind.EVOLVE, unit_id=uid, route=evolution["to"],
                                      card_instance_id=instance, choice_ids=choice))
    return out


def _replace_options(rules: DataRegistry, unit: Dict[str, Any], stage: int) -> List[List[str]]:
    """槽未满：不替换（一个空选项）；槽满：每个可替换的技能一个选项。"""
    if len(unit["skills"]) < _slots(rules, stage):
        return [[]]
    return [[REPLACE_PREFIX + s["id"]] for s in unit["skills"] if not s["exclusive"]]


def _slots(rules: DataRegistry, stage: int) -> int:
    growth = rules.ruleset.growth
    return int(growth["evolved_skill_slots"]) if stage >= 1 else int(growth["base_skill_slots"])


def _links(view: Dict[str, Any], rules: DataRegistry, player: int, revision: int) -> List[GameAction]:
    you = view["you"]
    out = []  # type: List[GameAction]
    if you["link_used"] or int(view["meta"]["round"]) < int(rules.ruleset.link_start_round):
        return out
    active = [u for u in view["own_units"] if u["life"] == "ACTIVE" and u["position"] is not None]
    for index, first in enumerate(active):
        for second in active[index + 1:]:
            if manhattan(first["position"], second["position"]) > int(rules.ruleset.link_range):
                continue                                # 距离在触发时还会再查；这里先不生成
            for link_id in sorted(rules.fusions):
                if rules.fusions[link_id].satisfied_by(_tags(first), _tags(second)):
                    out.append(GameAction(player, revision, ActionKind.LINK, unit_id=int(first["id"]),
                                          target_unit=int(second["id"]), route=link_id))
    return out


def system_candidates(view: Dict[str, Any], rules: DataRegistry, player: int,
                      revision: int) -> List[GameAction]:
    you = view["you"]
    units = [u for u in view["own_units"] if u["life"] == "ACTIVE" and u["can_act"]]
    out = []  # type: List[GameAction]
    for card in you["hand"]:
        out.extend(_card_plays(view, rules, card, player, revision))
        for unit in units:
            if card["kind"] == "tm":
                out.extend(_learns(rules, card, unit, player, revision))
            if not you["discard_used"] and int(unit["ep"]) < int(unit["max_ep"]):
                out.append(GameAction(player, revision, ActionKind.DISCARD_FOR_ENERGY, unit_id=int(unit["id"]),
                                      card_instance_id=int(card["instance"])))
    growth = rules.ruleset.growth
    for unit in units:
        uid = int(unit["id"])
        out.extend(_evolves(view, rules, unit, player, revision))
        if unit["eviolite"]:
            out.append(GameAction(player, revision, ActionKind.UNEQUIP_EVIOLITE, unit_id=uid))
        if (not unit["specialized"] and int(unit["xp"]) >= int(growth["specialize_xp"])
                and int(you["fragments"]) >= int(growth["specialize_fragments"])):
            out.extend(GameAction(player, revision, ActionKind.SPECIALIZE, unit_id=uid, route=route)
                       for route in ("atk", "arm", "ep"))
        if unit["position"] is not None and view["tiles"][unit["position"]]["terrain"] in ("relic", "core"):
            out.append(GameAction(player, revision, ActionKind.CLAIM, unit_id=uid))
    out.extend(_links(view, rules, player, revision))
    for route in ("ace", "resonance", "hegemony", "suppression"):
        for unit in (units if route == "ace" else [None]):
            out.append(GameAction(player, revision, ActionKind.DECLARE, route=route,
                                  unit_id=None if unit is None else int(unit["id"])))
    if you["can_emergency_wake"]:
        out.append(GameAction(player, revision, ActionKind.EMERGENCY_WAKE))
    return out
