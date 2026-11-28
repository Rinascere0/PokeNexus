"""情报：线索、等级提升、身份揭示。

每个玩家独立获得情报；情报等级不是单位激活状态。

| L0 | 仅地形                         |
| L1 | 线索：生命 / 能量 / 电磁 / 物资 / 无反应 |
| L2 | 真实类别、阵营；宝可梦给出属性/定位；陷阱只知"危险" |
| L3 | 身份、当前 HP、基础面板、公开技能与装备     |

线索映射（优先级 电 > 幽灵 > 其他）：电属性单位或雷电球 = 电磁；幽灵单位、碎片、裂隙 = 能量；
其他单位、拟态 = 生命；道具 = 物资；空 = 无反应。
"""

from typing import Any, Dict, Optional

from ..enums import ContentKind, ElementType, IntelLevel
from ..model_game import GameState, PlayerState
from ..model_units import IntelRecord, UnitIntel, UnitState, UnitStatsSnapshot

CLUE_ELECTRIC = "electric"
CLUE_ENERGY = "energy"
CLUE_LIFE = "life"
CLUE_ITEM = "item"
CLUE_NONE = "none"

CLUE_TEXT = {
    CLUE_ELECTRIC: "电磁", CLUE_ENERGY: "能量", CLUE_LIFE: "生命",
    CLUE_ITEM: "物资", CLUE_NONE: "无反应",
}

_TRAPS = (ContentKind.VOLTORB, ContentKind.DECOY)


def unit_clue(unit: UnitState) -> str:
    if ElementType.ELECTRIC in unit.types:
        return CLUE_ELECTRIC
    if ElementType.GHOST in unit.types:
        return CLUE_ENERGY
    return CLUE_LIFE


def tile_clue(state: GameState, tile: int) -> str:
    """按真值给出某个格的线索（只有情报等级 ≥ L1 的玩家才会被展示）。"""
    content = state.tiles[tile]
    kind = content.content_kind
    if kind == ContentKind.DORMANT_UNIT:
        unit = state.units[content.content_payload]  # type: ignore[index]
        return unit_clue(unit)
    if kind == ContentKind.VOLTORB:
        return CLUE_ELECTRIC
    if kind in (ContentKind.FRAGMENT, ContentKind.RIFT):
        return CLUE_ENERGY
    if kind == ContentKind.DECOY:
        return CLUE_LIFE
    if kind == ContentKind.ITEM:
        return CLUE_ITEM
    active = state.unit_at(tile)
    if active is not None and active.is_active:
        return unit_clue(active)
    return CLUE_NONE


def get_tile_record(player: PlayerState, tile: int) -> IntelRecord:
    record = player.tile_intel.get(tile)
    if record is None:
        record = IntelRecord(tile_id=tile)
        player.tile_intel[tile] = record
    return record


def get_unit_intel(state: GameState, player_id: int, unit: UnitState) -> UnitIntel:
    """取（必要时新建）某玩家对某**敌方**单位的档案，并分配稳定的匿名令牌。

    己方单位不建档（己方单位的信息是完整的，也不需要令牌）。
    """
    if unit.owner == player_id:
        raise ValueError("不对己方单位建立敌方档案：unit %d / player %d" % (unit.id, player_id))
    player = state.players[player_id]
    intel = player.unit_intel.get(unit.id)
    if intel is None:
        token = "T%d" % (len(player.token_by_unit) + 1)
        player.token_by_unit[unit.id] = token
        intel = UnitIntel(unit_id=unit.id)
        player.unit_intel[unit.id] = intel
    return intel


def snapshot_unit(unit: UnitState) -> UnitStatsSnapshot:
    return UnitStatsSnapshot(
        species_id=unit.species_id, types=list(unit.types), role=unit.role,
        movement=unit.movement, hp=unit.hp, max_hp=unit.max_hp, atk=unit.atk,
        arm=unit.arm, mov=unit.mov, skills=list(unit.skills), eviolite=unit.eviolite,
    )


def reveal_identity(state: GameState, player_id: int, unit: UnitState) -> bool:
    """让某玩家得知某单位的身份（L3）。返回是否是首次揭示。"""
    intel = get_unit_intel(state, player_id, unit)
    first_time = not intel.species_known
    intel.species_known = True
    intel.level = IntelLevel.L3
    intel.stats = snapshot_unit(unit)
    intel.skills = list(unit.skills)
    intel.eviolite = unit.eviolite
    intel.eviolite_known = True
    if unit.position is not None:
        intel.last_position = unit.position
        intel.last_seen_revision = state.revision
    return first_time


def refresh_stats(state: GameState, player_id: int, unit: UnitState) -> None:
    """已揭示身份且当前可见的敌人：面板实时更新。"""
    intel = state.players[player_id].unit_intel.get(unit.id)
    if intel is not None and intel.species_known:
        intel.stats = snapshot_unit(unit)
        intel.skills = list(unit.skills)
        intel.eviolite = unit.eviolite


def raise_unit_intel(state: GameState, player_id: int, unit: UnitState) -> Dict[str, Any]:
    """对某个敌方单位的情报 +1 级（已可见的至少从 L2 起算）。返回给事件与预览用的结果。"""
    intel = get_unit_intel(state, player_id, unit)
    result = {"unit_token": state.players[player_id].token_by_unit[unit.id],
              "tile": unit.position, "level": None, "changed": False}
    if intel.level >= IntelLevel.L3:
        result["level"] = IntelLevel.L3.name
        result["clue"] = unit_clue(unit)
        result["species_known"] = True
        return result
    base = intel.level
    if intel.current_visible and base < IntelLevel.L2:
        base = IntelLevel.L2
    new_level = IntelLevel(min(int(IntelLevel.L3), int(base) + 1))
    result["changed"] = True
    if new_level >= IntelLevel.L3:
        reveal_identity(state, player_id, unit)
    else:
        intel.level = new_level
        intel.last_position = unit.position
        intel.last_seen_revision = state.revision
    result["level"] = intel.level.name
    result["clue"] = unit_clue(unit)
    result["species_known"] = intel.species_known
    if intel.level >= IntelLevel.L2:
        result["types"] = [t.name.lower() for t in unit.types]
        result["role"] = unit.role.name.lower()
    return result


def raise_tile_intel(state: GameState, player_id: int, tile: int) -> Dict[str, Any]:
    """侦察一个格：情报 +1 级（最高 L3）。

    格里是敌方休眠单位时改走单位情报；是己方休眠单位时在 L2+ 标记为"已定位"。
    返回结果字典（等级、线索、类别……），供事件与预览使用。
    """
    player = state.players[player_id]
    content = state.tiles[tile]
    record = get_tile_record(player, tile)
    if content.content_kind == ContentKind.DORMANT_UNIT:
        unit = state.units[content.content_payload]  # type: ignore[index]
        if unit.owner != player_id:
            result = raise_unit_intel(state, player_id, unit)
            record.level = max(record.level, IntelLevel[result["level"]])
            record.content_kind = ContentKind.DORMANT_UNIT
            record.content_payload = None       # 真实单位 ID 不写进格记录，由单位档案按令牌管理
            record.clue = unit_clue(unit)
            record.unit_token = result["unit_token"]
            record.observed_revision = state.revision
            result["tile"] = tile
            return result
    if record.level >= IntelLevel.L3:
        return {"tile": tile, "level": IntelLevel.L3.name, "changed": False,
                "clue": tile_clue(state, tile)}
    record.level = IntelLevel(int(record.level) + 1)
    record.observed_revision = state.revision
    record.clue = tile_clue(state, tile)        # 快照：之后不随真值变化
    result = {"tile": tile, "level": record.level.name, "changed": True,
              "clue": tile_clue(state, tile)}
    kind = content.content_kind
    if record.level >= IntelLevel.L2:
        if kind in _TRAPS:
            record.content_kind = ContentKind.VOLTORB      # L2：只知"危险"
            record.content_payload = None
        else:
            record.content_kind = kind
            record.content_payload = content.content_payload
            if kind == ContentKind.DORMANT_UNIT:
                unit = state.units[content.content_payload]  # type: ignore[index]
                unit.located = True
                result["own_unit_id"] = unit.id
    if record.level >= IntelLevel.L3:
        if kind in _TRAPS:
            record.trap_type = kind
            result["trap"] = kind.name.lower()
        elif kind == ContentKind.ITEM:
            result["item"] = state.card_defs.get(content.content_payload)
    if record.level >= IntelLevel.L2:
        result["kind"] = ("danger" if kind in _TRAPS else kind.name.lower())
    return result


def scout_tile(state: GameState, player_id: int, tile: int) -> Dict[str, Any]:
    """侦察一个格（规则书 §3.1）：暗格或可疑格提升一级；已清理且无隐藏单位则"无反应"。"""
    content = state.tiles[tile]
    if content.content_kind != ContentKind.NONE:
        return raise_tile_intel(state, player_id, tile)
    seen = state.unit_at(tile)
    if seen is not None and seen.owner != player_id:
        result = raise_unit_intel(state, player_id, seen)
        result["tile"] = tile
        return result
    return {"tile": tile, "level": None, "changed": False, "clue": None}


def locate_unit(state: GameState, player_id: int, unit: UnitState) -> UnitIntel:
    """让某玩家**定位**某个敌方单位：至少 L2（属性/定位），并记下它此刻的位置。不揭示身份。"""
    intel = get_unit_intel(state, player_id, unit)
    if intel.level < IntelLevel.L2:
        intel.level = IntelLevel.L2
    intel.last_position = unit.position
    intel.last_seen_revision = state.revision
    return intel


def _snapshot_tile(player: PlayerState, state: GameState, tile: int, content) -> IntelRecord:
    record = get_tile_record(player, tile)
    record.level = IntelLevel.L3
    record.content_kind = content.content_kind
    record.content_payload = content.content_payload
    record.observed_revision = state.revision
    record.clue = tile_clue(state, tile)
    return record


def note_own_dormant(state: GameState, player_id: int, tile: int) -> None:
    """强袭打到自己未定位的休眠伙伴：伙伴从此已定位，格记录为其真值。"""
    content = state.tiles[tile]
    record = _snapshot_tile(state.players[player_id], state, tile, content)
    record.content_kind = ContentKind.DORMANT_UNIT
    state.units[content.content_payload].located = True  # type: ignore[index]


def note_tile_hit(state: GameState, player_id: int, tile: int) -> None:
    """玩家的攻击命中了一个未清理格：他从此确知这一格里有什么（裂隙），或它已被清空。"""
    content = state.tiles[tile]
    player = state.players[player_id]
    if content.content_kind == ContentKind.NONE:
        record = get_tile_record(player, tile)
        record.level = IntelLevel.L3
        record.content_kind = None
        record.content_payload = None
        record.trap_type = None
        record.unit_token = None
        record.observed_revision = state.revision
        record.clue = tile_clue(state, tile)
    else:
        _snapshot_tile(player, state, tile, content)


def known_unit_level(state: GameState, player_id: int, unit_id: int) -> Optional[IntelLevel]:
    intel = state.players[player_id].unit_intel.get(unit_id)
    return None if intel is None else intel.level


def role_and_types(unit: UnitState) -> Dict[str, Any]:
    return {"role": unit.role.name.lower(), "types": [t.name.lower() for t in unit.types],
            "movement": unit.movement.name.lower()}
