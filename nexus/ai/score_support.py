"""辅助类行动的评分：自身 / 友军技能、卡牌、培养（进化、学习、专精、辉石）、蓄力、警戒、
弃牌转换、融合链接，以及天气卡。返回"局面价值的估计"，不含费用。
"""

from typing import Any, Dict, Optional

from ..core.actions import CommandOption, GameAction
from ..core.constants import manhattan
from ..core.enums import CardKind, ElementType, Weather
from ..core.systems.damage import weather_power_delta
from .knowledge import Board
from .score_map import scout_value

REPLACE_PREFIX = "replace:"


def _own_unit(board: Board, unit_id: Optional[int]) -> Optional[Dict[str, Any]]:
    return next((u for u in board.view["own_units"] if u["id"] == unit_id), None)


def _hidden(board: Board, tile: int) -> bool:
    info = board.tiles[tile]
    return info["terrain"] == "grass" or bool(info["field"] and info["field"]["kind"] == "smoke")


def _skill_def(board: Board, skill_id: str):
    return board.defs.skills[skill_id]


# ------------------------------------------------------------------ 通用收益

def heal_value(board: Board, unit: Dict[str, Any], amount: int) -> float:
    """回复 amount HP 的价值；如果这让单位脱离"会被击倒"的威胁，再加上脱险的收益。"""
    gained = min(int(amount), int(unit["max_hp"]) - int(unit["hp"]))
    value = float(board.w.heal) * gained
    position = int(unit["position"])
    if gained and board.lethal(position, unit) and not board.lethal(position, unit, int(unit["hp"]) + gained):
        value += float(board.w.survival)
    return value


def _wants_ep(board: Board, unit: Dict[str, Any]) -> bool:
    """这个单位本轮还有没有用得上 EP 的技能（现在付不起、AP 还够）。"""
    if not unit["can_act"] or int(board.you["ap"]) < 2:
        return False
    return any(int(s["ep"]) > int(unit["ep"]) for s in unit["skills"])


def ep_value(board: Board, unit: Dict[str, Any], amount: int) -> float:
    gained = min(int(amount), int(unit["max_ep"]) - int(unit["ep"]))
    if gained <= 0:
        return 0.0
    return 4.0 if _wants_ep(board, unit) else 0.5


def _smoke_value(board: Board, unit: Dict[str, Any]) -> float:
    position = int(unit["position"])
    if _hidden(board, position):
        return -2.0
    return 5.0 if board.danger(position, unit) > 0 else -2.0


def skill_def_value(board: Board, skill_id: str) -> float:
    """一个技能对这个 AI 的固定价值（学技能、比较进化分支用）。"""
    skill = _skill_def(board, skill_id)
    if skill.is_damage and not skill.is_delayed:
        return 4.0 * (skill.damage_power + 2) + 0.5 * int(skill.range)
    effects = [(str(e["op"]), str(e.get("kind", ""))) for e in skill.effects]
    if ("status", "protect") in effects:
        return 9.0
    if ("status", "sleep") in effects:                 # 睡觉：回复 3 但自己睡眠
        return 4.0
    if any(op == "heal" for op, _ in effects):
        amount = next(int(e["amount"]) for e in skill.effects if e["op"] == "heal")
        return 4.0 * amount
    if ("status", "leech") in effects:
        return 14.0
    if any(op == "shield" for op, _ in effects):
        return 5.0
    if ("status", "weaken") in effects and any(op == "damage" for op, _ in effects):
        return 6.0
    if any(op == "move_bonus" for op, _ in effects):
        return 4.0
    if any(op == "scout" for op, _ in effects):
        return 6.0
    return 3.0                                         # 烟幕、帮助……


# ------------------------------------------------------------------ 技能

def self_skill(board: Board, unit: Dict[str, Any], skill: Dict[str, Any], action: GameAction) -> float:
    position = int(unit["position"])
    danger = board.danger(position, unit)
    value = 0.0
    for effect in skill["effects"]:
        op = effect["op"]
        if op == "heal":
            value += heal_value(board, unit, int(effect["amount"]))
        elif op == "shield":
            amount = int(effect["amount"])
            if danger > 0:
                value += 3.0 * amount
            if board.lethal(position, unit) and danger < int(unit["hp"]) + int(unit["shield"]) + amount:
                value += float(board.w.survival)
        elif op == "status" and effect["on"] == "self":
            kind = str(effect["kind"])
            if kind == "protect":
                protected = any(s["kind"] == "protect" for s in unit["statuses"])
                value += (8.0 if danger >= 3 else -3.0) if not protected else -3.0
        elif op == "field":
            value += _smoke_value(board, unit)
        elif op == "move_bonus":
            to_goal = board.goal_distances(unit)
            ahead = to_goal.get(position, 0) if to_goal else 0
            value += 2.0 * int(effect["amount"]) if ahead > int(effect["amount"]) else -3.0
        elif op == "scout":
            value += sum(scout_value(board, int(t)) for t in action.payload.get("scout_tiles", []))
    return value


def ally_skill(board: Board, unit: Dict[str, Any], skill: Dict[str, Any], action: GameAction) -> float:
    ally = _own_unit(board, action.target_unit)
    if ally is None:
        return 0.0
    value = 0.0
    for effect in skill["effects"]:
        if effect["op"] == "heal":
            value += heal_value(board, ally, int(effect["amount"]))
        elif effect["op"] == "restore_ep":
            value += ep_value(board, ally, int(effect["amount"]))
    return value


# ------------------------------------------------------------------ 卡牌

def _weather_value(board: Board, weather: Weather) -> float:
    value = 0.0
    for unit in board.units:
        for skill in unit["skills"]:
            if skill["is_damage"] and skill["element"]:
                value += 2.0 * weather_power_delta(weather, ElementType[str(skill["element"]).upper()])
    for enemy in board.enemies:
        for skill_id in enemy.get("skills") or []:
            skill = board.defs.skills.get(skill_id)
            if skill is not None and skill.is_damage and skill.element is not None:
                value -= 2.0 * weather_power_delta(weather, skill.element)
    if weather == Weather.RAIN:                        # 雨天立即清除火焰
        value += 2.0 * sum(1 for info in board.tiles if info["field"] and info["field"]["kind"] == "fire")
    return value


def card(board: Board, option: CommandOption) -> float:
    action = option.action
    card = next(c for c in board.you["hand"] if c["instance"] == action.card_instance_id)
    definition = board.defs.cards[card["id"]]
    if definition.kind == CardKind.WEATHER:
        return _weather_value(board, definition.weather) - float(
            board.w.table("card_keep_value").get(card["id"], 3))
    unit = board.unit_of(option)
    assert unit is not None
    if definition.kind == CardKind.EVIOLITE:
        return 9.0 if int(unit["xp"]) == 0 else 2.0    # 辉石挡住进化：只在离进化还很远时值得
    value = 0.0
    for effect in definition.effects:
        if effect["op"] == "heal":
            value += heal_value(board, unit, int(effect["amount"]))
        elif effect["op"] == "restore_ep":
            value += ep_value(board, unit, int(effect["amount"]))
        elif effect["op"] == "field":
            value += _smoke_value(board, unit)
        elif effect["op"] == "scout":
            value += sum(scout_value(board, int(t)) for t in action.payload.get("scout_tiles", []))
    return value


# ------------------------------------------------------------------ 培养与其他

def _replaced(board: Board, action: Any) -> float:
    """命令里被替换掉的旧技能的价值（打八折：它毕竟还在）。"""
    for item in action.choice_ids:
        if item.startswith(REPLACE_PREFIX):
            return 0.8 * skill_def_value(board, item[len(REPLACE_PREFIX):])
    return 0.0


def evolve(board: Board, option: CommandOption) -> float:
    action = option.action
    unit = board.unit_of(option)
    assert unit is not None
    evolution = next(e for e in board.defs.species[unit["species_id"]].evolutions if e.to == action.route)
    delta = evolution.stat_delta
    value = float(board.w.evolve) + 2.0                      # 最大 HP 与当前 HP 各 +2
    value += 4.0 * int(delta.get("atk", 0)) + 3.0 * int(delta.get("arm", 0)) + 2.0 * int(delta.get("mov", 0))
    value += skill_def_value(board, evolution.new_skill) - _replaced(board, action)
    if action.card_instance_id is not None:
        value += 1.0                                    # 进化石没有别的用途；碎片还要留给专精
    return value


def learn(board: Board, option: CommandOption) -> float:
    action = option.action
    card = next(c for c in board.you["hand"] if c["instance"] == action.card_instance_id)
    return skill_def_value(board, str(board.defs.cards[card["id"]].teach)) - _replaced(board, action)


def specialize(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    route = option.action.route
    value = float(board.w.specialize) - 4.0              # 2 碎片
    if route == "atk":
        value += 2.0 if int(unit["atk"]) >= 2 else 0.0
    elif route == "ep":
        value -= 6.0
    return value


def unequip_eviolite(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    ready = any(int(unit["xp"]) >= int(e["xp_cost"]) for e in unit["evolves"])
    return 9.0 if ready else -25.0                      # 解除当轮不能进化：只为下一步进化而解除


def charge(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    return ep_value(board, unit, int(board.defs.ruleset.ep_charge)) if _wants_ep(board, unit) else -3.0


def guard(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    position = int(unit["position"])
    if int(unit["ep"]) < 1 or board.lethal(position, unit):
        return -4.0
    for enemy in board.enemies:
        profile = board.enemy_profile(enemy)
        if manhattan(int(enemy["position"]), position) <= profile["mov"] + profile["reach"] + 2:
            return float(board.w.guard)
    return -4.0


def discard_for_energy(board: Board, option: CommandOption) -> float:
    action = option.action
    unit = board.unit_of(option)
    assert unit is not None
    card = next(c for c in board.you["hand"] if c["instance"] == action.card_instance_id)
    gain = 4.0 if _wants_ep(board, unit) else 0.5
    return gain - float(board.w.table("card_keep_value").get(card["id"], 3))


def link(board: Board, option: CommandOption) -> float:
    action = option.action
    first = _own_unit(board, action.unit_id)
    second = _own_unit(board, action.target_unit)
    if first is None or second is None:
        return 0.0

    def elements(unit: Dict[str, Any]) -> set:
        return set(str(s["element"]) for s in unit["skills"] if s["is_damage"])

    value = float(board.w.link) + (int(first["hp"]) + int(second["hp"])) / 6.0
    if action.route == "grow_together":
        value += 2.0
    elif action.route in ("conductive_network", "fire_wing", "oasis"):
        pair = elements(first) | elements(second)
        value += 4.0 if pair & {"water", "fire"} else 0.0
    return value
