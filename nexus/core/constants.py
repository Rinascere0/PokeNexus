"""棋盘常量与坐标工具。

坐标 ``x, y ∈ [0, 8]``，``y = 0`` 为第 1 行，``x = 0`` 为 A 列；格 ID = ``y * 9 + x``。
邻接次序固定 **上、左、右、下**。凡未显式指定的目标，一律按格 ID 升序。
"""

from typing import List, Tuple

BOARD_SIZE = 9
TILE_COUNT = BOARD_SIZE * BOARD_SIZE
PLAYER_COUNT = 2
TEAM_SIZE = 6

MASK32 = 0xFFFFFFFF
MASK64 = 0xFFFFFFFFFFFFFFFF

# 方向索引：0 上(y-1)、1 左(x-1)、2 右(x+1)、3 下(y+1)
UP, LEFT, RIGHT, DOWN = 0, 1, 2, 3
DIRECTIONS = ((0, -1), (-1, 0), (1, 0), (0, 1))

_COL_LABELS = "ABCDEFGHI"


def tile_id(x: int, y: int) -> int:
    return y * BOARD_SIZE + x


def tile_x(tile: int) -> int:
    return tile % BOARD_SIZE


def tile_y(tile: int) -> int:
    return tile // BOARD_SIZE


def in_bounds(x: int, y: int) -> bool:
    return 0 <= x < BOARD_SIZE and 0 <= y < BOARD_SIZE


def neighbors(tile: int) -> Tuple[int, ...]:
    """四邻，按 上、左、右、下 的次序，过滤越界。"""
    x, y = tile_x(tile), tile_y(tile)
    result = []
    for dx, dy in DIRECTIONS:
        nx, ny = x + dx, y + dy
        if in_bounds(nx, ny):
            result.append(tile_id(nx, ny))
    return tuple(result)


def manhattan(a: int, b: int) -> int:
    """两格之间的曼哈顿距离（格 ID）。"""
    return abs(tile_x(a) - tile_x(b)) + abs(tile_y(a) - tile_y(b))


def within(center: int, radius: int, include_self: bool = False) -> List[int]:
    """与 center 曼哈顿距离 ≤ radius 的所有格，按格 ID 升序。"""
    out = []
    cx, cy = tile_x(center), tile_y(center)
    for y in range(max(0, cy - radius), min(BOARD_SIZE, cy + radius + 1)):
        rem = radius - abs(y - cy)
        for x in range(max(0, cx - rem), min(BOARD_SIZE, cx + rem + 1)):
            if not include_self and x == cx and y == cy:
                continue
            out.append(tile_id(x, y))
    out.sort()
    return out


def ring(center: int, radius: int) -> List[int]:
    """与 center 曼哈顿距离恰好等于 radius 的格，按格 ID 升序。"""
    cx, cy = tile_x(center), tile_y(center)
    out = []
    for y in range(max(0, cy - radius), min(BOARD_SIZE, cy + radius + 1)):
        dx = radius - abs(y - cy)
        for x in (cx - dx, cx + dx):
            if in_bounds(x, y) and not (x == cx and y == cy):
                out.append(tile_id(x, y))
    out = sorted(set(out))
    return out


def line_tiles(origin: int, direction: int, length: int) -> List[int]:
    """从 origin 沿某方向、距离 1..length 的格（越界即止），不含起点。"""
    dx, dy = DIRECTIONS[direction]
    x, y = tile_x(origin), tile_y(origin)
    out = []
    for _ in range(length):
        x += dx
        y += dy
        if not in_bounds(x, y):
            break
        out.append(tile_id(x, y))
    return out


def direction_between(origin: int, target: int) -> int:
    """相邻两格 origin → target 的方向索引；不相邻则抛 ValueError。"""
    dx, dy = tile_x(target) - tile_x(origin), tile_y(target) - tile_y(origin)
    for idx, (ddx, ddy) in enumerate(DIRECTIONS):
        if (dx, dy) == (ddx, ddy):
            return idx
    raise ValueError("tiles are not adjacent: %r -> %r" % (origin, target))


def opposite(direction: int) -> int:
    return {UP: DOWN, DOWN: UP, LEFT: RIGHT, RIGHT: LEFT}[direction]


def tile_name(tile: int) -> str:
    """格 ID → "E5" 这样的坐标名（仅显示用）。"""
    return "%s%d" % (_COL_LABELS[tile_x(tile)], tile_y(tile) + 1)


def enemy_of(player: int) -> int:
    return 1 - player
