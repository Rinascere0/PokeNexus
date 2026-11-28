"""棋盘：地形通行性与可达搜索。

通行规则（规则书 §2、§3.2）：
- 陆：平地、草丛、高台、桥、遗迹、核心
- 水行：陆地全部 + 水域
- 飞：陆地全部 + 水域，可越过岩壁
- 穿墙：陆地全部，可越过岩壁，不可越过水域
岩壁任何单位都不能停留；有冰面的水格对陆地单位可通行。
"""

from typing import Callable, Dict, List, Optional

from ..constants import neighbors
from ..constants import DIRECTIONS, in_bounds, neighbors, tile_x, tile_y
from ..enums import ContentKind, FieldKind, MovementType, Terrain
from ..model_units import TileState, UnitState

LAND = (Terrain.PLAIN, Terrain.GRASS, Terrain.HIGH, Terrain.BRIDGE, Terrain.RELIC, Terrain.CORE)
#: 没有隐藏内容、也不放资源的地形
SPECIAL = (Terrain.WATER, Terrain.BRIDGE, Terrain.RELIC, Terrain.CORE)
#: 可以承载隐藏内容的暗格地形
DARK = (Terrain.PLAIN, Terrain.GRASS, Terrain.HIGH)

_PASSABLE = {
    MovementType.LAND: set(LAND),
    MovementType.WATER_WALK: set(LAND) | {Terrain.WATER},
    MovementType.FLY: set(LAND) | {Terrain.WATER},
    MovementType.PHASE: set(LAND),
}


def can_stand(movement: MovementType, terrain: Terrain, field: FieldKind = FieldKind.NONE) -> bool:
    """该移动类型的单位能否停留在这种地形上。"""
    if terrain == Terrain.WALL:
        return False
    if terrain in _PASSABLE[movement]:
        return True
    return terrain == Terrain.WATER and field == FieldKind.ICE


def can_cross(movement: MovementType, terrain: Terrain, field: FieldKind = FieldKind.NONE) -> bool:
    """能否经过（不停留）：飞行与穿墙可越过岩壁。"""
    if can_stand(movement, terrain, field):
        return True
    return terrain == Terrain.WALL and movement in (MovementType.FLY, MovementType.PHASE)


def unit_can_stand(unit: UnitState, tile: TileState) -> bool:
    return can_stand(unit.movement, tile.terrain, tile.field)


def unit_can_cross(unit: UnitState, tile: TileState) -> bool:
    return can_cross(unit.movement, tile.terrain, tile.field)


def tile_has_hidden_content(tile: TileState) -> bool:
    return tile.content_kind != ContentKind.NONE


def has_line_of_sight(terrain: List[Terrain], source: int, target: int) -> bool:
    """从 source 到 target：是否存在一条不经过岩壁的最短路径（不含起点，含终点判定）。"""
    sx, sy = tile_x(source), tile_y(source)
    tx, ty = tile_x(target), tile_y(target)
    if sx == tx and sy == ty:
        return True
    xs = list(range(sx, tx + (1 if tx >= sx else -1), 1 if tx >= sx else -1))
    ys = list(range(sy, ty + (1 if ty >= sy else -1), 1 if ty >= sy else -1))
    ok = [[False] * len(ys) for _ in xs]
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            here = in_bounds(x, y)
            blocked = here and terrain[y * 9 + x] == Terrain.WALL and not (x == tx and y == ty)
            reach = (i == 0 and j == 0)
            if i > 0 and ok[i - 1][j]:
                reach = True
            if j > 0 and ok[i][j - 1]:
                reach = True
            ok[i][j] = reach and here and not blocked
    return ok[-1][-1]


def reachable(start: int, max_steps: int,
              crossable: Callable[[int], bool],
              enterable: Callable[[int], bool]) -> Dict[int, Optional[int]]:
    """广度优先搜索：返回 可**经过**的格 → 上一步格（起点不在结果中）。

    crossable(tile)：能否经过该格（决定搜索是否继续穿过它）；
    enterable(tile)：能否停留（只决定它能不能当终点）。
    结果里可能含有"可经过但不可停留"的格（例如飞行单位眼里的岩壁），
    调用方在把结果当作终点之前必须再用 enterable 过滤。邻接按格 ID 升序展开，顺序稳定。
    """
    parents = {}  # type: Dict[int, Optional[int]]
    frontier = [start]
    seen = {start}
    for _step in range(max_steps):
        nxt = []  # type: List[int]
        for cur in frontier:
            for nxt_tile in sorted(neighbors(cur)):
                if nxt_tile in seen:
                    continue
                if not (crossable(nxt_tile) or enterable(nxt_tile)):
                    continue
                seen.add(nxt_tile)
                parents[nxt_tile] = cur
                nxt.append(nxt_tile)
        frontier = nxt
        if not frontier:
            break
    return parents


def path_to(parents: Dict[int, Optional[int]], target: int) -> List[int]:
    """由 reachable 的结果还原到 target 的路径（不含起点）。"""
    path = []  # type: List[int]
    cur = target  # type: Optional[int]
    while cur is not None and cur in parents:
        path.append(cur)
        cur = parents[cur]
    path.reverse()
    return path


def push_destination(origin: int, target: int, away_from: Optional[int] = None,
                     direction: Optional[int] = None) -> Optional[int]:
    """被推动的单位从 target 被推到哪一格。

    direction 给出时沿该方向一格；否则沿 origin→target 的主轴（绝对差较大轴，平局取 x 轴）
    远离 origin 一格。越界返回 None。
    """
    if direction is not None:
        dx, dy = DIRECTIONS[direction]
    else:
        ox, oy = tile_x(origin), tile_y(origin)
        tx, ty = tile_x(target), tile_y(target)
        ddx, ddy = tx - ox, ty - oy
        if abs(ddx) >= abs(ddy) and ddx != 0:
            dx, dy = (1 if ddx > 0 else -1), 0
        elif ddy != 0:
            dx, dy = 0, (1 if ddy > 0 else -1)
        else:
            return None
    nx, ny = tile_x(target) + dx, tile_y(target) + dy
    return ny * 9 + nx if in_bounds(nx, ny) else None


def sorted_tiles(tiles) -> List[int]:
    return sorted(set(tiles))
