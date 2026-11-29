"""选秀、部署、强化 / 裂隙 / 战斗惯性的选择。都只在合法命令里挑，平分按稳定键。"""

from typing import Any, Dict, List, Optional

from ..core.actions import CommandOption, GameAction
from ..core.constants import manhattan, tile_y, within
from ..core.enums import MovementType, SkillShape
from . import nav
from .base import AgentContext
from .knowledge import Board
from .score_map import move_value
from .weights import Weights

SKIP = "skip"
UNIT_PREFIX = "unit:"
_RANGED = (SkillShape.LINE, SkillShape.TARGET, SkillShape.BLAST)


# ------------------------------------------------------------------ 选秀

def species_value(defs: Any, species_id: str) -> float:
    """一只宝可梦的基础面板与技能的估值：HP + 3×ATK + 2×ARM + MOV + 技能威力，再看射程、进化空间与移动类型。"""
    species = defs.species[species_id]
    stats = species.stats
    value = float(stats.hp + 3 * stats.atk + 2 * stats.arm + stats.mov)
    powers = [defs.skills[s].damage_power for s in species.skills
              if defs.skills[s].is_damage and not defs.skills[s].is_delayed]
    value += 3.0 * (max(powers or [0]) + 1)
    if any(defs.skills[s].shape in _RANGED and defs.skills[s].range >= 2 for s in species.skills):
        value += 3.0
    if species.evolutions:
        value += 4.0
    if species.movement != MovementType.LAND:
        value += 1.5
    return value


def _matches(species: Any, slot: Dict[str, Any]) -> bool:
    """公开的定位 / 属性 / 移动类型与这只宝可梦相符。"""
    return (species.role.name.lower() == slot["role"]
            and [t.name.lower() for t in species.types] == list(slot["types"])
            and species.movement.name.lower() == slot["movement"])


def slot_value(defs: Any, slots: List[Dict[str, Any]], slot: Dict[str, Any]) -> float:
    """槽卡的估值。明牌按面板；暗牌按"剩余池里与公开信息相符的宝可梦"取平均——
    规则书 §2.1 允许根据剩余池推理，池就是公开的 12 只基础宝可梦。"""
    if slot.get("species_id"):
        return species_value(defs, slot["species_id"])
    shown = set(s["species_id"] for s in slots if s["is_open"])
    pool = [sid for sid in defs.base_species_ids if sid not in shown and _matches(defs.species[sid], slot)]
    if not pool:
        return 16.0
    return sum(species_value(defs, sid) for sid in pool) / float(len(pool))


def draft_pick(context: AgentContext, weights: Weights) -> GameAction:
    view = context.view
    slots = view["draft"]["slots"]
    mine = [s for s in slots if s["owner"] == view["meta"]["viewer"]]
    my_types = set(t for s in mine for t in s["types"])
    my_roles = set(s["role"] for s in mine)
    best = None  # type: Optional[CommandOption]
    top = None  # type: Optional[Any]
    for option in context.options:
        slot = next(s for s in slots if s["unit_id"] == option.action.payload["slot"])
        value = slot_value(context.defs, slots, slot)
        value += 2.0 * sum(1 for t in slot["types"] if t not in my_types)   # 阵容的属性覆盖
        value += 1.0 if slot["role"] not in my_roles else 0.0
        key = (-round(value * 10.0), option.action.sort_key())
        if top is None or key < top:
            best, top = option, key
    assert best is not None
    return best.action


# ------------------------------------------------------------------ 部署

def _start_value(defs: Any, grid: nav.Grid, initial: Dict[str, Any], tile: int) -> float:
    """起点：离中央遗迹近，周围没探索的暗格多（规则书保证起点附近 3 格内有资源）。"""
    steps = nav.distances(initial, grid, start=int(defs.ruleset.central_relic_tile)).get(tile)
    value = -20.0 if steps is None else -1.5 * float(steps)
    return value + 0.8 * sum(1 for t in within(tile, 2) if t in grid.unknown)


def _ambush_value(grid: nav.Grid, unit: Dict[str, Any], tile: int, start: int) -> float:
    """潜伏伙伴：选皮厚或机动性高的；放在起点旁边，唤醒只要 1 AP、不用绕路。"""
    from ..core.constants import manhattan  # noqa: E402

    value = (int(unit["hp"]) + 2 * int(unit["atk"]) + int(unit["mov"])) / 4.0
    gap = manhattan(tile, start)
    value += 6.0 if gap == 1 else -2.0 * (gap - 1)
    value += 0.5 * abs(int(tile_y(start)) - int(tile_y(tile)))      # 顺手往中间挪一点
    return value + 0.3 * sum(1 for t in within(tile, 1) if t in grid.unknown)


def deploy_pick(context: AgentContext, weights: Weights) -> GameAction:
    view = context.view
    defs = context.defs
    info = view["deploy"]
    grid = nav.Grid(view["tiles"])
    initial = next(u for u in view["own_units"] if u["id"] == info["initial_unit_id"])
    cache = {}  # type: Dict[int, float]
    best = None  # type: Optional[CommandOption]
    top = None  # type: Optional[Any]
    for option in context.options:
        payload = option.action.payload
        start, tile = int(payload["initial_tile"]), int(payload["ambush_tile"])
        if start not in cache:
            cache[start] = _start_value(defs, grid, initial, start)
        unit = next(u for u in view["own_units"] if u["id"] == payload["ambush_unit_id"])
        value = cache[start] + _ambush_value(grid, unit, tile, start)
        key = (-round(value * 10.0), option.action.sort_key())
        if top is None or key < top:
            best, top = option, key
    assert best is not None
    return best.action


# ------------------------------------------------------------------ 运行期选择

def _augment_value(board: Board, augment_id: str, units: List[int]) -> float:
    """强化的固定估值（augments.json 的 ai_value）加上眼下的修正；``units`` 是随命令指定的单位。"""
    defs = board.defs
    value = float(defs.augments[augment_id].ai_value)
    active = [u for u in board.units]
    if augment_id == "last_stand" and len(active) <= 2:
        value += 30.0                                   # 每只回复 3 HP 而不是 1
    elif augment_id == "little_giant":
        value += 3.0 * sum(1 for u in active if int(u["stage"]) == 0)
    elif augment_id == "lone_monarch":
        value += max((int(u["atk"]) for u in board.view["own_units"] if u["id"] in units), default=0)
    elif augment_id == "final_resonance":
        value += sum(int(u["rp"]) for u in board.view["own_units"] if u["id"] in units)
    return value


def choose(context: AgentContext, weights: Weights) -> GameAction:
    """CHOOSE：route 是 momentum（战斗惯性的免费移动）、rift（裂隙，可以放弃）或 augment（三选一）。"""
    route = context.options[0].action.route
    if route != "momentum":
        board = Board(context, weights)
        best, top = None, None  # type: Optional[CommandOption], Optional[Any]
        for option in context.options:
            ids = option.action.choice_ids
            value = 4.0 if ids == [SKIP] else _augment_value(
                board, ids[0], [int(ref[len(UNIT_PREFIX):]) for ref in ids[1:]])
            key = (-round(value * 10.0), option.action.sort_key())
            if top is None or key < top:
                best, top = option, key
        assert best is not None
        return best.action

    board = Board(context, weights)
    unit_id = int(context.view["pending"]["context"]["unit_id"])
    unit = next(u for u in board.view["own_units"] if u["id"] == unit_id)
    best, top = None, 0.0
    for option in context.options:
        item = option.action.choice_ids[0]
        if item == SKIP:
            continue
        value = move_value(board, unit, int(item))      # 免费移动：只看站位好不好
        if value > top + 1e-9:
            best, top = option, value
    if best is not None:
        return best.action
    return next(o for o in context.options if o.action.choice_ids == [SKIP]).action
