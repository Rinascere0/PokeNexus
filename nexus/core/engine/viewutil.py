"""视图工具：在 PlayerView（纯 dict）上做的各种查询。供校验器与候选生成共用。"""

from typing import Any, Dict, List, Optional

from ..constants import manhattan, neighbors
from ..data.registry import DataRegistry
from ..enums import FieldKind, MovementType, Terrain
from .costs import augment_fresh


def own_unit(view: Dict[str, Any], unit_id: Optional[int]) -> Optional[Dict[str, Any]]:
    if unit_id is None:
        return None
    for unit in view["own_units"]:
        if unit["id"] == unit_id:
            return unit
    return None


def enemy_unit(view: Dict[str, Any], target: Any) -> Optional[Dict[str, Any]]:
    """按令牌或已揭示的单位 ID 找敌方单位档案。"""
    for unit in view["enemy_units"]:
        if unit["token"] == target or unit["unit_id"] == target:
            return unit
    return None


def tile_passable(unit: Dict[str, Any], tile: Dict[str, Any]) -> bool:
    """该单位能否停留在该格（按公开的地形与场地判断）。"""
    terrain = Terrain[tile["terrain"].upper()]
    if terrain == Terrain.WALL:
        return False
    field_kind = FieldKind[tile["field"]["kind"].upper()] if tile["field"] else FieldKind.NONE
    if terrain == Terrain.WATER:
        if field_kind == FieldKind.ICE:
            return True
        return MovementType[unit["movement"].upper()] in (MovementType.WATER_WALK, MovementType.FLY)
    return True


def tile_crossable(unit: Dict[str, Any], tile: Dict[str, Any]) -> bool:
    """能否经过该格：飞行与穿墙可越过岩壁（但不可停留）。"""
    if tile_passable(unit, tile):
        return True
    return (Terrain[tile["terrain"].upper()] == Terrain.WALL
            and MovementType[unit["movement"].upper()] in (MovementType.FLY, MovementType.PHASE))


def tile_enterable(unit: Dict[str, Any], tile: Dict[str, Any]) -> Optional[str]:
    """按玩家已知信息判断能否进入该格；可以则返回 None，否则返回错误码。"""
    if not tile_passable(unit, tile):
        return "TILE_NOT_PASSABLE"
    if tile["occupant"] is not None or tile["own_unit"] is not None:
        return "TILE_OCCUPIED"
    if not tile["cleared"]:
        intel = tile.get("intel")
        if not (intel and intel["level"] in ("L2", "L3") and intel.get("kind") == "empty"):
            return "TILE_NOT_CLEARED"
    return None


def check_path(view: Dict[str, Any], unit: Dict[str, Any], path: List[int], max_steps: int) -> Optional[str]:
    """逐步校验移动路径（不含起点）。合法返回 None。

    中途各格只需**可以经过**（飞行、穿墙可越过岩壁）；最后一格必须**可以停留**。
    中途各格同样不能有已知单位、不能是未清理的暗格——不可穿越单位或未知内容。
    """
    if not path or len(path) > max_steps:
        return "ILLEGAL_PATH"
    position = unit["position"]
    seen = set()
    for index, step in enumerate(path):
        if step in seen or position is None or step not in neighbors(position):
            return "ILLEGAL_PATH"
        seen.add(step)
        tile = view["tiles"][step]
        last = index == len(path) - 1
        if last:
            error = tile_enterable(unit, tile)
        else:
            error = None if tile_crossable(unit, tile) else "TILE_NOT_PASSABLE"
            if error is None and (tile["occupant"] is not None or tile["own_unit"] is not None):
                error = "TILE_OCCUPIED"
            elif error is None and not tile["cleared"]:
                intel = tile.get("intel")
                if not (intel and intel["level"] in ("L2", "L3") and intel.get("kind") == "empty"):
                    error = "TILE_NOT_CLEARED"
        if error:
            return error
        position = step
    return None


def move_budget(view: Dict[str, Any], unit: Dict[str, Any]) -> int:
    """本次可移动格数：有效 MOV；灵巧步伐使本方本轮首次移动 +1。"""
    steps = int(unit["effective_mov"])
    if augment_fresh(view, "nimble_steps"):
        steps += 1
    return steps


def scout_range(view: Dict[str, Any], rules: DataRegistry) -> int:
    rng = rules.ruleset.scout_range
    if augment_fresh(view, "omniscience") or "omniscience" in view["you"]["augments"]:
        rng += 1
    return rng


def scout_target_problem(view: Dict[str, Any], tile: Dict[str, Any]) -> Optional[str]:
    """该格能否作为侦察目标。可疑格（草丛/烟雾）总是可以侦察——是否藏着敌人只有执行时才知道。"""
    if tile["terrain"] == "grass" or (tile["field"] and tile["field"]["kind"] == "smoke"):
        return None
    if tile["cleared"]:
        return "TILE_NOT_DARK"
    intel = tile.get("intel")
    if intel and intel["level"] == "L3":
        return "ALREADY_REVEALED"
    return None


def _skill_view(view: Dict[str, Any], unit: Dict[str, Any], skill_id: Optional[str]) -> Optional[Dict[str, Any]]:
    for skill in unit["skills"]:
        if skill["id"] == skill_id:
            return skill
    return None
