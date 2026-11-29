"""对局屏的选目标逻辑（不依赖 Qt）。

把"点了行动栏的哪个按钮"翻译成：棋盘上该高亮哪些格、点某一格对应哪条合法命令、
悬停时该把哪些格标成作用范围。合法目标**完全**来自引擎给出的合法命令（``CommandOption``），
这里只做归并与查表，不做任何规则判断。
"""

from typing import Any, Dict, List, Optional

from ..core.actions import CommandOption, GameAction
from ..core.enums import ActionKind
from ..core.engine.forecast import covered_tiles
from .view_model import skill_of, unit_of

#: 要在棋盘上点一格的行动，以及它们的高亮（绿：移动 / 唤醒；黄：侦察 / 探索；红：攻击）
BOARD_KINDS = frozenset((ActionKind.MOVE, ActionKind.MOVE_EXPLORE, ActionKind.EXPLORE, ActionKind.SCOUT, ActionKind.AWAKEN,
                         ActionKind.BASIC_ATTACK, ActionKind.SKILL))
HIGHLIGHT = {
    ActionKind.MOVE: "move", ActionKind.AWAKEN: "move",
    ActionKind.EXPLORE: "range", ActionKind.MOVE_EXPLORE: "range", ActionKind.SCOUT: "range",
    ActionKind.BASIC_ATTACK: "target", ActionKind.SKILL: "target",
}
SKIP = "skip"


def target_tile(option: CommandOption) -> Optional[int]:
    """选目标时要点的那一格：移动是终点，自身搜索类技能是侦察的那一格，其余是 target_tile。"""
    action = option.action
    if action.kind == ActionKind.MOVE:
        return int(action.path[-1]) if action.path else None
    if action.kind == ActionKind.SKILL:
        tiles = (action.payload or {}).get("scout_tiles")
        if tiles:
            return int(tiles[0])
    return None if action.target_tile is None else int(action.target_tile)


def group_of(options: List[CommandOption], kind: ActionKind, unit_id: Optional[int],
             skill_id: Optional[str] = None) -> List[CommandOption]:
    """某个单位（或玩家全局，unit_id 为 None）的某一类合法命令。"""
    return [o for o in options
            if o.action.kind == kind and o.action.unit_id == unit_id
            and (kind != ActionKind.SKILL or o.action.skill_id == skill_id)]


class Targeting(object):
    """正在为 (行动类型, 单位, 技能) 选目标：``tiles`` 是可以点的格 → 命令。

    同一格可能对应几条合法命令（移动探索：先走到不同位置，再探索同一格暗格）。``tiles`` 里留的是
    路径最短的那条——悬停预览用它；``choices_at`` 给出全部，玩家点了这一格之后再让他选是哪一条。
    """

    __slots__ = ("kind", "unit_id", "skill_id", "tiles", "variants")

    def __init__(self, kind: ActionKind, unit_id: Optional[int], skill_id: Optional[str],
                 options: List[CommandOption]) -> None:
        self.kind, self.unit_id, self.skill_id = kind, unit_id, skill_id
        self.tiles = {}  # type: Dict[int, CommandOption]
        self.variants = {}  # type: Dict[int, List[CommandOption]]   # 格 → 这一格对应的全部合法命令
        for option in options:
            tile = target_tile(option)
            if tile is None:
                continue
            self.variants.setdefault(tile, []).append(option)
            current = self.tiles.get(tile)
            if current is None or len(option.action.path) < len(current.action.path):
                self.tiles[tile] = option

    def option_at(self, tile: int) -> Optional[CommandOption]:
        return self.tiles.get(tile)

    def choices_at(self, tile: int) -> List[CommandOption]:
        """点这一格可以提交的全部合法命令（只有一条时就不必再选）。"""
        return list(self.variants.get(tile, ()))

    def highlights(self) -> Dict[int, str]:
        return dict((tile, HIGHLIGHT.get(self.kind, "range")) for tile in self.tiles)


def start_targeting(options: List[CommandOption], kind: ActionKind, unit_id: Optional[int],
                    skill_id: Optional[str] = None) -> Optional[Targeting]:
    """进入选目标状态。没有这类合法命令时返回 None；返回的目标状态里 ``tiles`` 为空
    （自身 / 周围技能、蓄力、警戒……不需要点格）时，调用方直接走确认。"""
    group = group_of(options, kind, unit_id, skill_id)
    return Targeting(kind, unit_id, skill_id, group) if group else None


def footprint(option: CommandOption, view: Dict[str, Any]) -> List[int]:
    """悬停预览时标成"作用范围"的格：移动的整条路径、技能覆盖的范围、侦察 / 探索 / 攻击的那一格。"""
    action = option.action
    kind = action.kind
    if kind in (ActionKind.MOVE, ActionKind.MOVE_EXPLORE):
        tiles = [int(t) for t in action.path]
        return tiles + ([int(action.target_tile)] if action.target_tile is not None else [])
    if kind == ActionKind.SKILL:
        tiles = [int(t) for t in (action.payload or {}).get("scout_tiles") or []]
        if tiles:
            return tiles
        skill, unit = skill_of(view, action.unit_id, action.skill_id), unit_of(view, action.unit_id)
        return list(covered_tiles(view, unit, skill, action.target_tile)) if skill and unit else []
    return [int(action.target_tile)] if action.target_tile is not None else []


def momentum_tiles(options: List[CommandOption]) -> Dict[int, CommandOption]:
    """战斗惯性的免费移动：可以移到的格 → 命令（"跳过"不在这里）。"""
    out = {}  # type: Dict[int, CommandOption]
    for option in options:
        ids = list(option.action.choice_ids)
        if option.action.kind == ActionKind.CHOOSE and option.action.route == "momentum" and ids and ids[0] != SKIP:
            out[int(ids[0])] = option
    return out


def momentum_skip(options: List[CommandOption]) -> Optional[CommandOption]:
    for option in options:
        if option.action.kind == ActionKind.CHOOSE and option.action.route == "momentum" \
                and list(option.action.choice_ids) == [SKIP]:
            return option
    return None


def path_of(action: GameAction) -> List[int]:
    """一条命令经过的格（含起点之外的全部格），给棋盘画路径线用。"""
    tiles = [int(t) for t in action.path]
    if action.kind == ActionKind.MOVE_EXPLORE and action.target_tile is not None:
        tiles.append(int(action.target_tile))
    return tiles
