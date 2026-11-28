"""目标解析（设计 04B §1.1）：由技能形状与命令目标算出**命中快照**。

真值里的阻挡（例如未知格里的休眠单位）只在**执行**时才让射线停下；
校验与预览不读取真值，所以不可能预先泄漏是否阻挡。

命中快照按格 ID 升序。空白的已清理格不产生命中，但仍属于"覆盖到的格"
（``covered``）：作用在命中格上的效果（潮湿等场地）会落到每一个覆盖到的格上。
"""

from dataclasses import dataclass, field
from typing import Any, List, Optional

from ..constants import line_tiles, manhattan, neighbors, tile_x, tile_y, within
from ..data.registry import DataRegistry
from ..enums import ContentKind, Projectile, SkillShape, Terrain
from ..model_game import GameState
from ..model_units import UnitState


@dataclass
class Hit(object):
    tile: int
    unit_id: Optional[int]              # 激活或休眠单位；None 表示只有格内容
    content_kind: ContentKind
    intercepted: bool = False         # 这一发原本打的是相邻友军，被该单位拦截


@dataclass
class Snapshot(object):
    hits: List[Hit] = field(default_factory=list)
    covered: List[int] = field(default_factory=list)   # 技能覆盖到的全部格（含空格），格 ID 升序
    direction: Optional[int] = None     # 直线技能的方向索引
    ray_end: Optional[int] = None       # 直线实际到达的最后一格


def resolve_unit_ref(state: GameState, actor: int, ref: Any) -> Optional[int]:
    """命令里的目标单位（己方/已揭示单位用整数 ID，身份未知的敌人用令牌）→ 真实单位 ID。"""
    if ref is None:
        return None
    if isinstance(ref, int):
        return ref
    for unit_id, token in state.players[actor].token_by_unit.items():
        if token == ref:
            return unit_id
    return None


def _hit_at(state: GameState, tile: int) -> Optional[Hit]:
    content = state.tiles[tile]
    unit_id = content.occupant_id
    if unit_id is None and content.content_kind == ContentKind.DORMANT_UNIT:
        unit_id = content.content_payload
    if unit_id is None and content.content_kind == ContentKind.NONE:
        return None
    return Hit(tile=tile, unit_id=unit_id, content_kind=content.content_kind)


def line_direction(origin: int, target: int) -> Optional[int]:
    """origin → target 的直线方向索引；不同行不同列则返回 None。"""
    dx, dy = tile_x(target) - tile_x(origin), tile_y(target) - tile_y(origin)
    if dx == 0 and dy == 0:
        return None
    if dx != 0 and dy != 0:
        return None
    if dy < 0:
        return 0                                  # 上
    if dx < 0:
        return 1                                  # 左
    if dx > 0:
        return 2                                  # 右
    return 3                                      # 下


def skill_range(state: GameState, caster: UnitState, registry: DataRegistry, skill) -> int:
    """施法者站在高台时，直线技能射程 +1。"""
    extra = 0
    if skill.shape == SkillShape.LINE and caster.position is not None \
            and state.tiles[caster.position].terrain == Terrain.HIGH:
        extra = 1
    return skill.range + extra


def resolve(state: GameState, registry: DataRegistry, caster: UnitState, skill,
            target_tile: Optional[int], target_unit_id: Optional[int]) -> Snapshot:
    position = caster.position
    assert position is not None
    snapshot = Snapshot()
    shape = skill.shape
    if shape == SkillShape.SELF:
        snapshot.hits = [Hit(position, caster.id, ContentKind.NONE)]
    elif shape == SkillShape.MELEE:
        hit = _hit_at(state, target_tile) if target_tile is not None else None
        snapshot.covered = [target_tile] if target_tile is not None else []
        snapshot.hits = [hit] if hit is not None else []
    elif shape == SkillShape.LINE:
        direction = line_direction(position, target_tile) if target_tile is not None else None
        if direction is not None:
            length = min(manhattan(position, target_tile),  # type: ignore[arg-type]
                         skill_range(state, caster, registry, skill))
            for tile in line_tiles(position, direction, length):
                if state.tiles[tile].terrain == Terrain.WALL:
                    break                          # 岩壁阻断且不受伤，也不被覆盖
                snapshot.covered.append(tile)
                hit = _hit_at(state, tile)
                if hit is not None:
                    snapshot.hits.append(hit)
                snapshot.ray_end = tile
                if skill.projectile == Projectile.NONE and hit is not None and hit.unit_id is not None:
                    break                          # 投射：遇第一个单位（激活或休眠）即停
            snapshot.direction = direction
    elif shape == SkillShape.BLAST:
        snapshot.covered = list(within(position, skill.range))     # 已按格 ID 升序
        for tile in snapshot.covered:
            hit = _hit_at(state, tile)
            if hit is not None:
                snapshot.hits.append(hit)
    elif shape in (SkillShape.TARGET, SkillShape.AREA):
        tiles = [target_tile] if target_tile is not None else []
        if shape == SkillShape.AREA:
            tiles += [t for t in neighbors(target_tile)]  # type: ignore[arg-type]
        snapshot.covered = sorted(set(tiles))
        for tile in snapshot.covered:
            hit = _hit_at(state, tile)
            if hit is not None:
                snapshot.hits.append(hit)
    elif shape == SkillShape.GLOBAL:
        if target_unit_id is not None:
            unit = state.units[target_unit_id]
            if unit.position is not None:
                snapshot.covered = [unit.position]
                snapshot.hits = [Hit(unit.position, unit.id, ContentKind.NONE)]
    snapshot.hits.sort(key=lambda hit: hit.tile)
    return snapshot
