"""移动、探索、侦察、唤醒、遗迹共鸣的评分。

这里返回的都是"局面价值的估计"，不含费用；AP / EP 成本由 ``evaluator`` 对每条命令统一加上。
"""

from typing import Any, Dict

from ..core.actions import CommandOption
from ..core.constants import manhattan
from .knowledge import Board


def _hidden(board: Board, tile: int) -> bool:
    info = board.tiles[tile]
    return info["terrain"] == "grass" or bool(info["field"] and info["field"]["kind"] == "smoke")


def standing_value(board: Board, unit: Dict[str, Any], tile: int) -> float:
    """单位站在 tile（相对它现在站的位置）的价值：威胁、掩护、高台、遗迹、反制敌方宣言。"""
    w = board.w
    position = int(unit["position"])
    if tile == position:
        return 0.0
    value = float(w.danger) * (board.danger(position, unit) - board.danger(tile, unit))
    if board.lethal(position, unit) and not board.lethal(tile, unit):
        value += float(w.survival)
    info = board.tiles[tile]
    if (board.danger(position, unit) > 0 and _hidden(board, tile) and not _hidden(board, position)
            and any(manhattan(int(e["position"]), tile) <= 4 for e in board.enemies)):
        value += float(w.cover)                        # 有威胁时躲进草丛 / 烟雾
    if info["terrain"] == "high" and any(s["shape"] == "line" for s in unit["skills"]):
        value += 1.0                                   # 直线射程 +1
    if board.tiles[position]["terrain"] == "relic" and board.tiles[position]["claim_owner"] == board.me:
        value += float(w.lose_relic)                   # 离开自己控制的遗迹
    owner = info["claim_owner"]
    if info["terrain"] == "relic":
        value += (8.0 if owner != board.me else 6.0) + (2.0 if tile == board.central else 0.0)
    elif tile == board.cores[board.foe]:
        value += 8.0 if owner != board.me else 4.0     # 敌方核心：终局 3 VP，压制路线的前提
    value += board.contest_bonus(tile, unit)
    if not board.block_tiles and not board.lethal(tile, unit):
        for relic in board.relics:                     # 站到对手控制的遗迹旁：制造争议
            if board.tiles[relic]["claim_owner"] == board.foe and manhattan(relic, tile) == 1:
                value += float(w.contest_relic)
    return value


def move_value(board: Board, unit: Dict[str, Any], dest: int) -> float:
    """从当前位置走到 dest 的价值（不含 AP）：站位价值 + 每靠近目标一格的收益。"""
    value = standing_value(board, unit, dest)
    to_goal = board.goal_distances(unit)
    if to_goal is not None:
        position = int(unit["position"])
        value += float(board.w.step) * (to_goal.get(position, 0) - to_goal.get(dest, to_goal.get(position, 0)))
    return value


def scout_value(board: Board, tile: int) -> float:
    """侦察这一格的情报价值。"""
    info = board.tiles[tile]
    if info["own_unit"] is not None or info["occupant"] is not None:
        return 0.0                                     # 己方单位所在的格不用侦察
    intel = info.get("intel")
    if not intel:
        return float(board.w.scout_info)
    return 2.0 if intel["level"] == "L1" else 0.0


def move(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    path = option.action.path
    return move_value(board, unit, path[-1] if path else int(unit["position"]))


def explore(board: Board, option: CommandOption) -> float:
    return board.explore_value(int(option.action.target_tile))


def move_explore(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    path = option.action.path
    return move_value(board, unit, path[-1] if path else int(unit["position"])) \
        + board.explore_value(int(option.action.target_tile))


def scout(board: Board, option: CommandOption) -> float:
    return scout_value(board, int(option.action.target_tile))


def awaken(board: Board, option: CommandOption) -> float:
    """唤醒相邻的己方休眠伙伴：伙伴越强越好。"""
    partner_id = board.tiles[int(option.action.target_tile)]["own_unit"]
    partner = next((u for u in board.view["own_units"] if u["id"] == partner_id), None)
    if partner is None:
        return float(board.w.awaken)
    strength = (int(partner["hp"]) + 2 * int(partner["atk"])) / 4.0
    return float(board.w.awaken) + strength


def claim(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    tile = int(unit["position"])
    info = board.tiles[tile]
    w = board.w
    if info["claim_owner"] != board.me:
        if info["terrain"] == "relic":
            return float(w.relic) + (float(w.central_relic_bonus) if tile == board.central else 0.0)
        if tile == board.cores[board.foe]:
            return float(w.relic) + float(w.enemy_core_bonus)
        return 0.5                                   # 己方核心：没有 CP 也没有贡献，只是顺手
    if info["terrain"] == "relic" and tile not in unit["relic_contributions"]:
        return 6.0                                   # 已在己方控制之下：补领这只单位的首个贡献
    return -50.0
