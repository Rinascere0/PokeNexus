"""给行动阶段的一条合法命令打分。

    score = 局面价值的估计 + 每 AP 成本 × AP + 每 EP 成本 × EP

AP / EP 成本对所有命令一视同仁地在这里加上（费用取自引擎算好的 ``CommandOption.cost``，
含疲劳与减免），各类行动自己的评分函数只估局面价值。结果乘以 ``scale`` 后取整。
"""

from typing import Callable, Dict

from ..core.actions import CommandOption
from ..core.enums import ActionKind
from . import score_combat, score_map, score_support
from .knowledge import Board

ValueFn = Callable[[Board, CommandOption], float]


def _end(_board: Board, _option: CommandOption) -> float:
    return 0.0


def _draw(board: Board, _option: CommandOption) -> float:
    """抽卡：手牌少时值得；接近上限时不抽——探索捡到的道具需要手牌有空位。"""
    hand = len(board.you["hand"])
    if hand <= 3:
        return float(board.w.draw)
    return 1.0 if hand == 4 else -6.0


def _declare(board: Board, option: CommandOption) -> float:
    """胜利宣言。王牌路线有几只合格时选最经打的那只。"""
    value = float(board.w.declare)
    unit = board.unit_of(option)
    if option.action.route == "ace" and unit is not None:
        value += float(int(unit["hp"]) + int(unit["arm"]))
    return value


def _emergency_wake(board: Board, _option: CommandOption) -> float:
    return float(board.w.emergency_wake)


def _skill(board: Board, option: CommandOption) -> float:
    unit = board.unit_of(option)
    assert unit is not None
    skill = next(s for s in unit["skills"] if s["id"] == option.action.skill_id)
    if skill["shape"] == "self":
        return score_support.self_skill(board, unit, skill, option.action)
    if skill["target_filter"] in ("ally", "other_ally"):
        return score_support.ally_skill(board, unit, skill, option.action)
    return score_combat.attack(board, option)


VALUES = {
    ActionKind.MOVE: score_map.move,
    ActionKind.MOVE_EXPLORE: score_map.move_explore,
    ActionKind.EXPLORE: score_map.explore,
    ActionKind.SCOUT: score_map.scout,
    ActionKind.AWAKEN: score_map.awaken,
    ActionKind.CLAIM: score_map.claim,
    ActionKind.BASIC_ATTACK: score_combat.attack,
    ActionKind.SKILL: _skill,
    ActionKind.PLAY_CARD: score_support.card,
    ActionKind.EVOLVE: score_support.evolve,
    ActionKind.LEARN: score_support.learn,
    ActionKind.SPECIALIZE: score_support.specialize,
    ActionKind.UNEQUIP_EVIOLITE: score_support.unequip_eviolite,
    ActionKind.CHARGE: score_support.charge,
    ActionKind.GUARD: score_support.guard,
    ActionKind.DISCARD_FOR_ENERGY: score_support.discard_for_energy,
    ActionKind.LINK: score_support.link,
    ActionKind.DRAW: _draw,
    ActionKind.DECLARE: _declare,
    ActionKind.EMERGENCY_WAKE: _emergency_wake,
    ActionKind.END: _end,
}  # type: Dict[int, ValueFn]


def value_option(board: Board, option: CommandOption) -> float:
    """一条合法命令的**局面价值估计**，不含 AP / EP 成本。"""
    return float(VALUES[option.action.kind](board, option))  # type: ignore[index]


def score_option(board: Board, option: CommandOption) -> int:
    """一条合法命令的分数 = 局面价值 + AP 成本 + EP 成本（越大越好；END 恒为 0）。"""
    value = value_option(board, option)
    value += float(board.w.ap) * float(option.ap) + float(board.w.ep) * float(option.cost.ep)
    return int(round(value * float(board.w.scale)))
