"""已知信息下的预览（规则书 §3.2、§11；规格书 §13）：技能覆盖哪些格、对已知目标大概能打多少。

只读 PlayerView 与公开定义，不接触真值——和校验一样，结构上不可能泄露隐藏信息：
- 用到的已知信息：己方面板、技能威力与属性、天气、目标属性（选秀公开）、目标可见的异常、
  身份已知时的目标面板
- 不知道的：对手的护甲（身份未知时）、护盾、强化与链接带来的额外伤害、暗格里挡路的东西
所以伤害给的是一个**范围**："已知伤害预览不包括未知强化"。
"""

from typing import Any, Dict, List, Optional

from ..constants import line_tiles, manhattan, neighbors, within
from ..data.registry import DataRegistry
from ..enums import ElementType, Weather
from ..systems.damage import weather_power_delta
from ..systems.targeting import line_direction

#: 强袭：一般属性、威力 0，不是技能（不受天气影响）
BASIC_ATTACK = {"id": None, "element": "normal", "effects": [{"op": "damage", "power": 0}], "basic": True}


def enemy_record(view: Dict[str, Any], token: Optional[str]) -> Optional[Dict[str, Any]]:
    """敌方单位档案（按匿名令牌）。没有档案返回 None。"""
    if token is None:
        return None
    for record in view["enemy_units"]:
        if record["token"] == token:
            return record
    return None


def enemy_at(view: Dict[str, Any], tile: int):
    """玩家锁定的该格上的敌人：当前可见的激活单位，或已识别（L2+）的休眠单位。
    返回 (档案, 是否休眠)；没有返回 (None, False)。"""
    info = view["tiles"][tile]
    occupant = info["occupant"]
    if isinstance(occupant, str):
        return enemy_record(view, occupant), False
    intel = info.get("intel")
    if intel:
        return enemy_record(view, intel.get("unit_token")), True
    return None, False


def covered_tiles(view: Dict[str, Any], unit: Dict[str, Any], skill: Dict[str, Any],
                  target_tile: Optional[int]) -> List[int]:
    """技能以 target_tile 为目标时会覆盖到的格（按玩家已知信息；格 ID 升序）。
    暗格里未知的阻挡只有执行时才知道，这里不会提前体现。"""
    position = unit["position"]
    shape = skill["shape"]
    if shape == "self":
        return [position]
    if shape in ("melee", "target"):
        return [target_tile] if target_tile is not None else []
    if shape == "line":
        if target_tile is None:
            return []
        direction = line_direction(position, target_tile)
        if direction is None:
            return []
        tiles = view["tiles"]
        bonus = 1 if tiles[position]["terrain"] == "high" else 0       # 高台：直线射程 +1
        out = []  # type: List[int]
        for tile in line_tiles(position, direction, min(manhattan(position, target_tile),
                                                        int(skill["range"]) + bonus)):
            if tiles[tile]["terrain"] == "wall":
                break                                   # 岩壁阻断且不被覆盖
            out.append(tile)
            if skill["projectile"] == "none" and (
                    tiles[tile]["occupant"] is not None or tiles[tile]["own_unit"] is not None):
                break                                   # 投射：遇到自己知道的单位就停
        return out
    if shape == "blast":
        return list(within(position, int(skill["range"])))
    if shape == "area":
        return sorted([target_tile] + list(neighbors(target_tile)))  # type: ignore[arg-type]
    return []                                           # global：作用在目标单位上


def _armor_bounds(rules: DataRegistry) -> Any:
    """公开图鉴里护甲的取值范围（最小, 最大）。身份未知的目标按这个范围估计。"""
    arms = [int(species.stats.arm) for species in rules.species.values()]
    return min(arms), max(arms)


def damage_estimate(view: Dict[str, Any], rules: DataRegistry, attacker: Dict[str, Any],
                    skill: Dict[str, Any], target: Dict[str, Any], dormant: bool = False
                    ) -> Optional[Dict[str, Any]]:
    """一次伤害对某个已知目标的估计范围。``skill`` 传 BASIC_ATTACK 表示强袭。
    返回 {min, max, immune, guarded, armor_known, hp}；不是伤害技能或目标已击倒时返回 None。"""
    blows = [effect for effect in skill["effects"] if effect["op"] == "damage"]
    if not blows or target.get("defeated"):
        return None
    element = ElementType[str(skill["element"]).upper()]
    types = [ElementType[str(name).upper()] for name in target["types"]]
    chart = rules.type_chart
    immune = (not dormant) and chart.is_immune(element, types)       # 休眠单位忽略属性表
    modifier = 0 if (dormant or immune) else chart.modifier(element, types)
    power = int(blows[0]["power"])
    weather = view["world"]["weather"]
    if not skill.get("basic"):
        power += weather_power_delta(Weather[str(weather).upper()], element)
    statuses = target.get("statuses") or []           # 只有目标当前可见时才有
    if statuses:
        power += int(blows[0].get("bonus_if_target_statused", 0))
    weakened = 1 if any(s["kind"] == "weaken" for s in attacker["statuses"]) else 0
    base = int(attacker["atk"]) + power - weakened + modifier
    stats = target.get("stats")
    if stats is not None:
        low = high = int(stats["arm"])
    else:
        low, high = _armor_bounds(rules)
    guarded = any(s["kind"] == "protect" for s in statuses)
    return {
        "min": 0 if guarded else (0 if immune else max(1, base - high)),
        "max": 0 if guarded else (0 if immune else max(1, base - low)),
        "immune": immune, "guarded": guarded,
        "armor_known": stats is not None,
        "hp": int(stats["hp"]) if stats is not None else None,
    }


def estimate_text(estimate: Optional[Dict[str, Any]]) -> str:
    """把估计结果写成给玩家看的一句话。"""
    if estimate is None:
        return ""
    if estimate["guarded"]:
        return "目标正处于守住：直接攻击伤害为 0"
    if estimate["immune"]:
        return "属性免疫：不会造成伤害"
    low, high = estimate["min"], estimate["max"]
    head = "预计伤害 %d" % low if low == high else "预计伤害 %d–%d（护甲未知）" % (low, high)
    return head + "（按已知信息，不含护盾与未知加成）"
