"""环境：天气、局部场地、元素连锁（规则书 §7.2；设计 04B §1.5、§3）。

- 同一时间只有一种天气；晴：火 +1、水 −1；雨：相反，并且立即清除全部火焰
- 每格最多一种局部场地，后施加者替换；默认持续 2 次轮末（含烟幕/隐匿的烟雾），
  只有烟雾弹卡牌产生的烟雾到本轮末
- 火焰：进入或轮末位于该格，1 固定伤害（每单位每轮合计一次）
- 潮湿：电技能命中潮湿单位时可向相邻潮湿敌人传导 1 固定伤害（每条命令最多一次）
- 冰面：水格对陆地单位可通行；消失时非法单位移到最近的合法已清理空格，无格则击倒
"""

from typing import Any, List, Optional

from ..constants import TILE_COUNT, manhattan, neighbors
from ..enums import FieldKind, Weather
from ..events import Ev
from ..model_units import UnitState
from . import board, damage, stability

#: 传导钩子（M3 的导电网络链接注册）：(ctx, caster, target) → True 表示已由链接替代普通传导
CONDUCTION_HOOKS = []  # type: List


def set_weather(ctx, weather: Weather) -> None:
    state = ctx.state
    state.weather = weather
    state.weather_remaining = 0 if weather == Weather.NONE else int(ctx.registry.ruleset.weather_duration)
    if weather == Weather.RAIN:
        for index, tile in enumerate(state.tiles):   # 下雨立即清除火焰
            if tile.field == FieldKind.FIRE:
                clear_field(ctx, index, reason="rain")
    ctx.emit(Ev.WEATHER_CHANGED, weather=weather.name.lower(), remaining=state.weather_remaining)


def set_field(ctx, tile: int, kind: FieldKind, owner: Optional[int] = None,
              source_unit_id: Optional[int] = None, duration: Optional[Any] = None) -> None:
    """创建或替换局部场地：同种场地重新施加会刷新持续时间，不同种则替换。

    ``duration`` 省略时取默认的轮末次数；烟雾弹卡牌传 ``ruleset.field_smoke_bomb``（到本轮末）。
    """
    state = ctx.state
    target = state.tiles[tile]
    target.field = kind
    target.field_owner = owner
    target.field_remaining = ctx.registry.ruleset.field_duration if duration is None else duration
    ctx.emit(Ev.FIELD_CREATED, tile=tile, field=kind.name.lower(), owner=owner,
             remaining=target.field_remaining, source_unit_id=source_unit_id)


def clear_field(ctx, tile: int, reason: str = "expired") -> None:
    target = ctx.state.tiles[tile]
    if target.field == FieldKind.NONE:
        return
    ctx.emit(Ev.FIELD_EXPIRED, tile=tile, field=target.field.name.lower(), reason=reason)
    target.field = FieldKind.NONE
    target.field_owner = None
    target.field_remaining = None


def on_enter_tile(ctx, unit: UnitState, tile: int) -> bool:
    """移动钩子：踏进火焰格受伤。返回单位是否被击倒（停止余下移动）。"""
    if ctx.state.tiles[tile].field != FieldKind.FIRE or unit.fire_hit_this_round:
        return False
    unit.fire_hit_this_round = True
    damage.fixed_damage(ctx, unit, ctx.registry.ruleset.fire_field_damage, cause="fire_field")
    return unit.is_defeated


def conduct(ctx, caster: UnitState, target: UnitState) -> bool:
    """电技能命中潮湿单位后的元素连锁。返回是否发生了传导。"""
    state = ctx.state
    if state.tiles[target.position].field != FieldKind.WET:  # type: ignore[index]
        return False
    for hook in CONDUCTION_HOOKS:
        if hook(ctx, caster, target):
            return True
    for tile in neighbors(target.position):       # type: ignore[arg-type]
        other = state.unit_at(tile)
        if other is None or other.owner == caster.owner:
            continue
        if state.tiles[tile].field != FieldKind.WET:
            continue
        ctx.is_chain = True
        ctx.emit(Ev.CHAIN_CONDUCTED, source_unit=target.id, target=other.id)
        damage.fixed_damage(ctx, other, ctx.registry.ruleset.conduction_damage,
                            source_unit_id=caster.id, cause="conduction")
        ctx.is_chain = False
        return True                               # 最多传导给一个
    return False


def _relocate_from_ice(ctx, tile: int) -> None:
    """冰面消失：仍停在水格上的非法单位移到最近的合法已清理空格；无格则被环境击倒。"""
    from ..engine.handlers import place_unit

    state = ctx.state
    unit = state.unit_at(tile)
    if unit is None or board.unit_can_stand(unit, state.tiles[tile]):
        return
    candidates = []  # type: List[int]
    for other in range(TILE_COUNT):
        content = state.tiles[other]
        if content.cleared and content.occupant_id is None and board.unit_can_stand(unit, content):
            candidates.append(other)
    candidates.sort(key=lambda other: (manhattan(tile, other), other))
    if not candidates:
        damage.knock_out(ctx, unit, None, cause="ice_melted")
        return
    origin = unit.position
    place_unit(state, unit, candidates[0])
    ctx.emit(Ev.MOVED, unit_id=unit.id, path=[], destination=unit.position,
             reason="ice_melted", origin=origin)
    stability.settle(ctx)


def round_end(ctx) -> None:
    """轮末：递减天气与场地持续时间；到期的场地消失（冰面消失时处理非法单位）。"""
    state = ctx.state
    if state.weather != Weather.NONE:
        state.weather_remaining -= 1
        if state.weather_remaining <= 0:
            set_weather(ctx, Weather.NONE)
    for tile in range(TILE_COUNT):
        content = state.tiles[tile]
        if content.field == FieldKind.NONE:
            continue
        if content.field_remaining == "round_end":
            kind = content.field
            clear_field(ctx, tile, reason="round_end")
            if kind == FieldKind.ICE:
                _relocate_from_ice(ctx, tile)
        elif isinstance(content.field_remaining, int):
            content.field_remaining -= 1
            if content.field_remaining <= 0:
                kind = content.field
                clear_field(ctx, tile, reason="expired")
                if kind == FieldKind.ICE:
                    _relocate_from_ice(ctx, tile)
