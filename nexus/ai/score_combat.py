"""强袭与攻击技能的评分：只按已知信息估计——看得见 / 已识别的敌人用 ``forecast`` 的伤害估计，
未知格按内容概率算期望（可能打中道具、碎片、陷阱或休眠单位）。

返回"局面价值的估计"，不含费用。
"""

from typing import Any, Dict

from ..core.actions import CommandOption
from ..core.constants import manhattan
from ..core.engine.forecast import BASIC_ATTACK, covered_tiles, damage_estimate, enemy_at, enemy_record
from ..core.enums import ActionKind, ElementType
from . import nav
from .knowledge import Board

#: 打到已知的陷阱：雷电球对攻击者造成固定伤害，陷阱风险权重再记一次
_TRAPS = ("danger", "voltorb", "decoy")


def _has_push(skill: Dict[str, Any]) -> bool:
    return any(effect["op"] == "push" for effect in skill["effects"])


def _deals_damage(skill: Dict[str, Any]) -> bool:
    return any(effect["op"] in ("damage", "delayed_damage") for effect in skill["effects"])


def status_value(board: Board, skill: Dict[str, Any], target: Dict[str, Any], dmg: float) -> float:
    """技能附带的异常对自己的价值：给敌人的是收益，给自己的（近身战的虚弱、睡觉的睡眠）是代价。
    伤害技能的附带异常要以"造成了伤害"为前提；不带伤害的技能（寄生种子）直接生效。"""
    value = 0.0
    table = board.w.table("status_value")
    applies = dmg > 0 or not _deals_damage(skill)
    for effect in skill["effects"]:
        if effect["op"] != "status":
            continue
        kind = str(effect["kind"])
        if effect["on"] == "self":
            value -= float(board.w.status) if kind == "weaken" else 10.0
        elif applies and not any(s["kind"] == kind for s in (target.get("statuses") or [])):
            value += float(table.get(kind, board.w.status))
    return value


def _counter_risk(board: Board, unit: Dict[str, Any], target: Dict[str, Any]) -> float:
    """挨近战攻击后，目标反击的可能损失（一般属性、威力 −1，消耗它的 EP 与反应次数）。"""
    mine = [ElementType[str(t).upper()] for t in unit["types"]]
    chart = board.defs.type_chart
    if chart.is_immune(ElementType.NORMAL, mine):
        return 0.0
    stats = target.get("stats")
    dealt = (int(stats["atk"]) if stats else 2) - 1 - int(unit["arm"]) + chart.modifier(ElementType.NORMAL, mine)
    dealt = max(1, dealt)
    chance = float(board.w.counter_chance) * (1.0 if stats else 0.6)
    risk = float(board.w.damage) * min(dealt, int(unit["hp"]) + int(unit["shield"]))
    if dealt >= int(unit["hp"]) + int(unit["shield"]):
        risk += 0.5 * float(board.w.kill)
    return chance * risk


def target_value(board: Board, unit: Dict[str, Any], skill: Dict[str, Any], target: Dict[str, Any],
                 dormant: bool, adjacent: bool) -> float:
    """对一名已知敌人用这个技能的收益：伤害、击倒、异常、唤醒它的代价、被反击的风险。"""
    w = board.w
    estimate = damage_estimate(board.view, board.defs, unit, skill, target, dormant)
    value, dmg, killed = 0.0, 0.0, False
    if estimate is not None:
        if not estimate["immune"] and not estimate["guarded"]:
            dmg = (estimate["min"] + estimate["max"]) / 2.0
            hp = estimate["hp"]
            value += float(w.damage) * (dmg if hp is None else min(dmg, hp))
            killed = hp is not None and estimate["min"] >= hp
            if killed:
                value += float(w.kill)
            elif hp is not None and estimate["max"] >= hp:
                value += 0.5 * float(w.kill)
    elif any(effect["op"] == "delayed_damage" for effect in skill["effects"]):
        value += 0.6 * float(w.damage) * _delayed_power(skill)   # 下一轮才结算，目标可能走开
    value += status_value(board, skill, target, dmg)
    for effect in skill["effects"]:
        if dmg > 0 and effect["op"] in ("push", "field"):
            value += 2.0 if effect["op"] == "push" else 1.5
    if dormant:
        value += 0.0 if killed else float(w.wake_enemy)   # 打醒一个敌方休眠单位
    elif dmg > 0 and adjacent and not killed and not skill.get("no_counter") and not _has_push(skill):
        value -= _counter_risk(board, unit, target)
    if killed and target["token"] == board.ace_token:
        value += float(w.block_declaration)              # 击倒敌方的王牌：它的宣言随之失效
    return value


def _delayed_power(skill: Dict[str, Any]) -> float:
    for effect in skill["effects"]:
        if effect["op"] == "delayed_damage":
            return float(effect["power"])
    return 0.0


def _ghost() -> Dict[str, Any]:
    """一个"属性与面板都不知道"的目标，用来估计打中未知格里休眠单位时的伤害。"""
    return {"token": "", "types": [], "stats": None, "defeated": False, "statuses": []}


def _tile_value(board: Board, unit: Dict[str, Any], skill: Dict[str, Any], tile: int) -> float:
    w = board.w
    info = board.tiles[tile]
    position = int(unit["position"])
    if nav.has_known_unit(info) or info["own_unit"] is not None:
        record, dormant = enemy_at(board.view, tile)
        if record is None:
            return 0.0                                  # 己方单位（含休眠伙伴）不受影响
        return target_value(board, unit, skill, record, dormant, manhattan(position, tile) == 1)
    if nav.is_unknown(info):
        plain, chance = board.unknown_hit_value(tile)
        if chance <= 0.0:
            return plain
        estimate = damage_estimate(board.view, board.defs, unit, skill, _ghost(), True)
        if estimate is None:
            return plain
        dmg = (estimate["min"] + estimate["max"]) / 2.0
        return plain + chance * (float(w.damage) * dmg + float(w.wake_enemy))
    intel = info.get("intel") or {}
    kind = intel.get("kind")
    if kind in _TRAPS:
        return float(w.trap_risk) - float(w.damage) * float(board.defs.ruleset.voltorb_damage)
    if kind == "item":
        return -float(w.item_value)
    if kind == "fragment":
        return -float(w.fragment_value)
    return 0.0                                         # 空格、裂隙、己方未定位的休眠伙伴


def attack(board: Board, option: CommandOption) -> float:
    action = option.action
    unit = board.unit_of(option)
    assert unit is not None
    if action.kind == ActionKind.BASIC_ATTACK:
        covered = [int(action.target_tile)]           # 强袭只打相邻的那一格
        skill = BASIC_ATTACK
    else:
        skill = next(s for s in unit["skills"] if s["id"] == action.skill_id)
        if skill["shape"] == "global":
            record = enemy_record(board.view, action.target_unit)
            return 0.0 if record is None else target_value(board, unit, skill, record, False, False)
        covered = covered_tiles(board.view, unit, skill, action.target_tile)
    value = 0.0
    for tile in covered:
        value += _tile_value(board, unit, skill, tile)
    return value
