"""视野（规则书 §3.2）。每次事务后为双方各重算一次。

- 范围：己方每个激活单位周围曼哈顿 ≤ 2 的格；若从单位到该格的所有最短路径都经过岩壁则不可见
- 敌方激活单位可见 ⟺ 在范围内 且（不在草丛/烟雾 或 与己方某激活单位相邻 或 被标记 或 已暴露）
- 相邻的敌方激活单位自动揭示身份（L3）
- 已知身份且当前可见的敌人面板实时更新；离开视野只保留最后已知位置
"""

from typing import List

from ..constants import manhattan
from ..enums import FieldKind, IntelLevel, StatusKind, Terrain
from ..model_game import GameState
from ..model_units import UnitState
from . import board, intel


def own_positions(state: GameState, viewer: int) -> List[int]:
    return [u.position for u in state.units if u.owner == viewer and u.is_active and u.position is not None]


def is_in_cover(state: GameState, tile: int) -> bool:
    """草丛或烟雾：可用于隐藏位置。"""
    content = state.tiles[tile]
    return content.terrain == Terrain.GRASS or content.field == FieldKind.SMOKE


def can_see(state: GameState, viewer: int, unit: UnitState, vision: int) -> bool:
    """viewer 能否看见 unit 的当前位置（unit 须为敌方激活单位）。"""
    if unit.owner == viewer or not unit.is_active or unit.position is None:
        return False
    mine = own_positions(state, viewer)
    if not any(manhattan(pos, unit.position) <= vision for pos in mine):
        return False
    if not any(board.has_line_of_sight([t.terrain for t in state.tiles], pos, unit.position)
               for pos in mine if manhattan(pos, unit.position) <= vision):
        return False
    if not is_in_cover(state, unit.position):
        return True
    if unit.exposed or unit.has_status(StatusKind.MARK):
        return True
    return any(manhattan(pos, unit.position) == 1 for pos in mine)


def recompute(state: GameState, viewer: int, vision: int) -> None:
    """重算 viewer 对所有敌方激活单位的可见性，并更新其档案。幂等。"""
    mine = own_positions(state, viewer)
    for unit in state.units:
        if unit.owner == viewer or not unit.is_active:
            continue
        record = state.players[viewer].unit_intel.get(unit.id)
        visible = can_see(state, viewer, unit, vision)
        if not visible and record is None:
            continue
        if record is None:
            record = intel.get_unit_intel(state, viewer, unit)
        if visible:
            if record.level < IntelLevel.L2:
                record.level = IntelLevel.L2
            record.last_position = unit.position
            record.last_seen_revision = state.revision
            if unit.position is not None and any(manhattan(pos, unit.position) == 1 for pos in mine):
                intel.reveal_identity(state, viewer, unit)
            if record.species_known:
                intel.refresh_stats(state, viewer, unit)
        record.current_visible = visible


def recompute_all(state: GameState, vision: int) -> None:
    for viewer in range(len(state.players)):
        recompute(state, viewer, vision)


def snapshot(state: GameState) -> List[dict]:
    """每个玩家当前"看得见哪些敌人"的快照；事务前后对比用来生成发现/失去踪影事件。"""
    out = []  # type: List[dict]
    for player in state.players:
        out.append(dict((uid, rec.current_visible) for uid, rec in player.unit_intel.items()))
    return out
