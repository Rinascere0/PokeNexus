"""AI 用的棋盘几何。全部只看 PlayerView 里"该玩家知道的东西"：
地形、公开的清理状态、玩家自己的情报、自己知道的单位位置。
"""

import heapq
from typing import Any, Dict, FrozenSet, List, Optional

from ..core.constants import TILE_COUNT, neighbors

#: 没有隐藏内容的地形（规则书 §2：桥、遗迹、核心、水域）
OPEN_TERRAIN = ("water", "bridge", "relic", "core")
_WATER_MOVES = ("water_walk", "fly")
_WALL_MOVES = ("fly", "phase")
_KNOWN_KINDS = ("empty", "item", "fragment", "rift", "dormant_unit", "danger", "voltorb", "decoy")
_NEIGHBORS = tuple(neighbors(tile) for tile in range(TILE_COUNT))


def can_stand(unit: Dict[str, Any], tile: Dict[str, Any]) -> bool:
    """按公开地形与场地，该单位能否停留在这一格。"""
    terrain = tile["terrain"]
    if terrain == "wall":
        return False
    if terrain == "water":
        field = tile["field"]["kind"] if tile["field"] else None
        return field == "ice" or unit["movement"] in _WATER_MOVES
    return True


def has_known_unit(tile: Dict[str, Any]) -> bool:
    """这一格上有玩家知道的单位（己方的、可见的敌人、已识别的休眠敌人）。"""
    return (tile["occupant"] is not None or tile["own_unit"] is not None
            or bool((tile.get("intel") or {}).get("unit_token")))


def is_unknown(tile: Dict[str, Any]) -> bool:
    """暗格，且玩家还不知道里面是什么。"""
    if tile["cleared"] or tile["terrain"] in OPEN_TERRAIN or tile["terrain"] == "wall":
        return False
    intel = tile.get("intel")
    return not (intel and intel.get("kind") in _KNOWN_KINDS)


class Grid(object):
    """一份投影里所有格的预计算（每次决策做一次）：哪些格内容未知、哪些格上有已知的单位、
    每种移动类型能走哪些格。"""

    def __init__(self, tiles: List[Dict[str, Any]]) -> None:
        self.tiles = tiles
        self.unknown = frozenset(t for t in range(TILE_COUNT) if is_unknown(tiles[t]))  # type: FrozenSet[int]
        self.occupied = frozenset(t for t in range(TILE_COUNT) if has_known_unit(tiles[t]))  # type: FrozenSet[int]
        self._passable = {}  # type: Dict[str, FrozenSet[int]]
        self._standable = {}  # type: Dict[str, FrozenSet[int]]

    def passable(self, movement: str) -> FrozenSet[int]:
        """这种移动类型能进入（经过或停留）的格。岩壁只有飞行 / 穿墙可以越过。"""
        table = self._passable.get(movement)
        if table is None:
            table = frozenset(t for t in range(TILE_COUNT)
                              if can_stand({"movement": movement}, self.tiles[t])
                              or (movement in _WALL_MOVES and self.tiles[t]["terrain"] == "wall"))
            self._passable[movement] = table
        return table

    def standable(self, movement: str) -> FrozenSet[int]:
        """这种移动类型能停留的格（岩壁谁都不能停留）。"""
        table = self._standable.get(movement)
        if table is None:
            table = frozenset(t for t in range(TILE_COUNT) if can_stand({"movement": movement}, self.tiles[t]))
            self._standable[movement] = table
        return table

    def free(self, unit: Dict[str, Any], tile: int) -> bool:
        """该单位能停留在这一格，且玩家知道上面没有单位。"""
        return tile in self.standable(unit["movement"]) and tile not in self.occupied


def distances(unit: Dict[str, Any], grid: Grid, start: Optional[int] = None,
              ignore: Optional[int] = None) -> Dict[int, int]:
    """从 start（默认是单位当前位置）到各格的步数估计（起点为 0；走不到的格不在结果里）。

    这是启发式的"还要走多远"，不是合法路径：未知暗格算 2 步（先探索才能走），飞行 / 穿墙可以把
    岩壁当作通路。``ignore`` 是算距离时要当作空格的格（正在给它算距离的单位自己站的那格）。
    """
    origin = int(unit["position"]) if start is None else int(start)
    passable = grid.passable(unit["movement"])
    unknown, occupied = grid.unknown, grid.occupied
    best = {origin: 0}  # type: Dict[int, int]
    queue = [(0, origin)]  # type: List[Any]
    push, pop = heapq.heappush, heapq.heappop
    while queue:
        cost, tile = pop(queue)
        if cost > best[tile]:
            continue
        for nxt in _NEIGHBORS[tile]:
            if nxt not in passable or (nxt in occupied and nxt != ignore):
                continue
            total = cost + (2 if nxt in unknown else 1)
            if total < best.get(nxt, 1 << 30):
                best[nxt] = total
                push(queue, (total, nxt))
    return best
