"""事件渲染共用的小工具：单位在某个观看者眼中该怎么称呼、看不看得见。

全部是只读函数——渲染发生在事务提交之后，绝不能改动状态
（否则 ``apply`` 返回的状态哈希会与历史记录里的对不上）。
"""

from typing import Any, Dict

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..enums import ElementType
from ..model_game import GameState

ROLE_TEXT = {"speed": "速度", "attack": "攻击", "defense": "防御", "balanced": "均衡",
             "technique": "技巧", "support": "支援"}
#: 属性的中文名（规则书 §5 属性表）。界面与日志都从这里取，不各自抄一份
TYPE_TEXT = {"normal": "一般", "fire": "火", "water": "水", "electric": "电", "grass": "草", "ice": "冰",
             "fighting": "格斗", "poison": "毒", "ground": "地面", "flying": "飞行", "psychic": "超能力",
             "bug": "虫", "rock": "岩石", "ghost": "幽灵", "dragon": "龙", "dark": "恶", "steel": "钢",
             "fairy": "妖精"}


def type_text(types) -> str:
    """几个属性写成"格斗/飞行"：每一项可以是 ``ElementType``，也可以是投影里的写法（小写的键）。
    表里没有的属性原样写出。"""
    names = [t.name.lower() if isinstance(t, ElementType) else str(t).lower() for t in types]
    return "/".join(TYPE_TEXT.get(name, name) for name in names)


def player_name(player: int) -> str:
    return ("蓝方", "红方")[player]


def owner_of(state: GameState, unit_id: Any) -> Any:
    return state.units[unit_id].owner if unit_id is not None else None


def sees(state: GameState, viewer: int, unit_id: int) -> bool:
    """viewer 此刻是否看得见这个敌方单位（只看 viewer 自己的档案）。"""
    record = state.players[viewer].unit_intel.get(unit_id)
    return record is not None and record.current_visible


def unit_label(state: GameState, registry: DataRegistry, viewer: int, unit_id: int) -> str:
    """观看者眼中某单位的名字：己方用真名；敌方用令牌，身份已知时附真名。"""
    unit = state.units[unit_id]
    species = registry.species[unit.species_id].name
    if unit.owner == viewer:
        where = tile_name(unit.position) if unit.position is not None else "未出场"
        return "%s（%s）" % (species, where)
    record = state.players[viewer].unit_intel.get(unit_id)
    token = state.players[viewer].token_by_unit.get(unit_id, "?")
    if record is not None and record.species_known:
        return "%s%s" % (species, token)
    return "敌方%s" % token


def foe_label(state: GameState, registry: DataRegistry, viewer: int, unit_id: int) -> str:
    """敌方单位的称呼；身份未知时附上属性/定位（选秀公开的信息），如"敌方T2（电·速度）"。"""
    label = unit_label(state, registry, viewer, unit_id)
    record = state.players[viewer].unit_intel.get(unit_id)
    if record is not None and record.species_known:
        return label
    brief = registry.species[state.units[unit_id].base_species_id]
    role = ROLE_TEXT.get(brief.role.name.lower(), "")
    return "%s（%s）" % (label, "·".join(part for part in (type_text(brief.types), role) if part))


def owes(state: GameState, viewer: int, *unit_ids: Any) -> bool:
    """这些单位里是否至少有一个属于观看者。"""
    return any(uid is not None and state.units[uid].owner == viewer for uid in unit_ids)


def pick(data: Dict[str, Any], *keys: str) -> Dict[str, Any]:
    """只保留允许给该观看者看的字段。"""
    return dict((key, data[key]) for key in keys if key in data)
