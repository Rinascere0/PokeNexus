"""控制（规则书 §10；设计 04C §5.1）：遗迹与核心的占领、稳定控制、CP。

- 占领只在 CLAIM 时设置，必须一直有己方激活单位站在其上且四邻没有激活敌人
- 每次位置、生命、激活状态变化后立即重算（见 stability.settle）：不满足即清除，
  **不会自动恢复**，要重新执行共鸣
- 隐藏的激活敌人同样造成争议
- 轮末：每座稳定遗迹为己方 +1 CP；核心不提供 CP，也不提供贡献
"""

from ..constants import neighbors
from ..enums import Terrain
from ..events import Ev

CLAIMABLE = (Terrain.RELIC, Terrain.CORE)


def has_adjacent_enemy(state, tile: int, player: int) -> bool:
    """该格四邻是否有 player 的激活敌人（隐藏的也算）。己方单位站在旁边不构成争议（规则书 §10"四邻无激活敌人"）。"""
    return any(unit.owner != player for unit in
               (state.unit_at(other) for other in neighbors(tile)) if unit is not None)


def is_stable(state, tile: int) -> bool:
    """该格当前是否处于稳定控制：有归属、归属方的激活单位站在其上、四邻没有激活敌人。"""
    content = state.tiles[tile]
    if content.claim_owner is None:
        return False
    unit = state.unit_at(tile)
    return (unit is not None and unit.owner == content.claim_owner
            and not has_adjacent_enemy(state, tile, content.claim_owner))


def stable_tiles(state, player: int, terrains=CLAIMABLE):
    """玩家当前稳定控制的格（按格 ID 升序），可按地形筛选。"""
    return [index for index, tile in enumerate(state.tiles)
            if tile.terrain in terrains and tile.claim_owner == player and is_stable(state, index)]


def settle(ctx) -> None:
    """清除所有不再稳定的控制。每次位置、生命、激活状态变化之后调用。"""
    state = ctx.state
    for index, tile in enumerate(state.tiles):
        if tile.claim_owner is not None and not is_stable(state, index):
            ctx.emit(Ev.CLAIM_LOST, tile=index, player=tile.claim_owner)
            tile.claim_owner = None


def take(ctx, unit, tile: int) -> bool:
    """单位执行共鸣：四邻有激活敌人（包括隐藏的）则失败，AP 不退。返回是否成功。"""
    if has_adjacent_enemy(state=ctx.state, tile=tile, player=unit.owner):
        ctx.emit(Ev.CLAIM_FAILED, tile=tile, player=unit.owner)     # 公开"有争议"的事实，不指出是谁
        return False
    ctx.state.tiles[tile].claim_owner = unit.owner
    ctx.emit(Ev.CLAIM_SET, tile=tile, player=unit.owner, unit_id=unit.id)
    return True


def award_cp(ctx) -> None:
    """轮末：每座稳定遗迹为己方 +1 CP。"""
    state = ctx.state
    for tile in stable_tiles(state, 0, (Terrain.RELIC,)) + stable_tiles(state, 1, (Terrain.RELIC,)):
        owner = state.tiles[tile].claim_owner
        state.players[owner].cp += 1
        ctx.emit(Ev.CP_GAINED, player=owner, tile=tile, amount=1, cp=state.players[owner].cp)
