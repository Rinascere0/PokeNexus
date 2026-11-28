"""行动执行器（M3）：共鸣、宣言、链接、紧急唤醒、卡牌与培养。

与 handlers.py 的约定相同：命令被校验器接受后才到这里，费用已由引擎扣除；
这里只调用各子系统在真值上结算。注册在导入时完成（见 wiring.py）。
"""

from ..enums import ActionKind, CardKind, Terrain, VictoryRoute
from ..events import Ev
from ..systems import augments, cards, control, develop, fusion, growth, intel, victory
from .context import RuleContext
from .handlers import awaken, register


@register(ActionKind.CLAIM)
def _claim(ctx: RuleContext, action, _v) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    tile = int(unit.position)  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    if not control.take(ctx, unit, tile):
        return                                   # 相邻有隐藏的激活敌人：失败，AP 不退
    if ctx.state.tiles[tile].terrain == Terrain.RELIC and tile not in unit.relic_contributions:
        unit.relic_contributions.append(tile)   # 每单位每座遗迹首次 +1 XP / +1 RP
        growth.note_relic(ctx, unit, tile)


@register(ActionKind.DECLARE)
def _declare(ctx: RuleContext, action, _v) -> None:
    route = VictoryRoute[str(action.route).upper()]
    victory.declare(ctx, route, action.unit_id if route == VictoryRoute.ACE else None)


@register(ActionKind.LINK)
def _link(ctx: RuleContext, action, _v) -> None:
    fusion.establish(ctx, ctx.state.units[action.unit_id],  # type: ignore[arg-type]
                     ctx.state.units[action.target_unit], str(action.route))  # type: ignore[arg-type]


@register(ActionKind.EMERGENCY_WAKE)
def _emergency_wake(ctx: RuleContext, _action, _v) -> None:
    """用游戏 RNG 在己方休眠单位（按 ID 排序）中均匀抽一只激活；位置与身份对双方公开。"""
    state = ctx.state
    dormant = sorted((u for u in state.units if u.owner == ctx.actor and u.is_dormant), key=lambda u: u.id)
    unit = dormant[state.rng.bounded(len(dormant))]
    awaken(ctx, unit)
    ctx.player().emergency_wake_used = True
    foe = state.players[1 - ctx.actor]
    intel.reveal_identity(state, foe.id, unit)
    foe.unit_intel[unit.id].last_position = unit.position
    ctx.emit(Ev.EMERGENCY_AWAKEN, player=ctx.actor, unit_id=unit.id, tile=unit.position)


@register(ActionKind.PLAY_CARD)
def _play_card(ctx: RuleContext, action, _v) -> None:
    player = ctx.player()
    card = ctx.registry.cards[ctx.state.card_defs[action.card_instance_id]]  # type: ignore[index]
    cards.play(ctx, action)
    if card.kind == CardKind.EVIOLITE:          # 装备辉石：+2 最大 HP 与当前 HP
        develop.equip_eviolite(ctx, ctx.state.units[action.unit_id])  # type: ignore[arg-type]
    if card.kind == CardKind.CONSUMABLE:
        augments.note_consumable(ctx, player)   # 资源回收
    if card.weather is not None:
        augments.note_weather(ctx, player)      # 天气循环


@register(ActionKind.DISCARD_FOR_ENERGY)
def _discard_for_energy(ctx: RuleContext, action, _v) -> None:
    cards.discard_for_energy(ctx, action)


@register(ActionKind.EVOLVE)
def _evolve(ctx: RuleContext, action, _v) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    evolution = next(e for e in ctx.registry.species[unit.species_id].evolutions if e.to == action.route)
    develop.evolve(ctx, unit, evolution, action.card_instance_id, develop.replaced_skill(action.choice_ids))


@register(ActionKind.UNEQUIP_EVIOLITE)
def _unequip_eviolite(ctx: RuleContext, action, _v) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    develop.unequip_eviolite(ctx, unit)


@register(ActionKind.SPECIALIZE)
def _specialize(ctx: RuleContext, action, _v) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    develop.specialize(ctx, unit, str(action.route))


@register(ActionKind.LEARN)
def _learn(ctx: RuleContext, action, _v) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    card = ctx.registry.cards[ctx.state.card_defs[action.card_instance_id]]  # type: ignore[index]
    develop.learn(ctx, unit, card.teach, action.card_instance_id,  # type: ignore[arg-type]
                  develop.replaced_skill(action.choice_ids))
