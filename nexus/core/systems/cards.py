"""卡牌（规则书 §7；设计 04C §2）：牌库、手牌、弃牌与卡牌效果。

- 牌库 ``state.deck`` 有序，牌库顶在列表末尾（pop）；弃牌不洗回
- 免费抽牌在手满或牌库空时跳过，且不移除牌库顶
- 地图道具是独立卡实例；用掉后进弃牌堆。进化石走 EVOLVE、学习机走 LEARN，成功才消耗
- 资源回收、天气循环（强化）由引擎在用卡成功后另行结算，本模块不知道强化的存在
"""

from typing import List, Optional

from ..enums import FieldKind
from ..events import Ev
from ..model_game import GameState, PlayerState
from ..model_units import UnitState
from . import combat_effects, damage, environment, intel


def draw_cards(ctx, player_id: int, count: int, reason: str = "draw") -> List[int]:
    """为某玩家抽至多 count 张；返回实际抽到的卡实例 ID。"""
    state = ctx.state
    rules = ctx.registry.ruleset
    player = state.players[player_id]
    drawn = []  # type: List[int]
    for _ in range(count):
        if len(player.hand) >= rules.hand_limit or not state.deck:
            break
        instance = state.deck.pop()
        player.hand.append(instance)
        drawn.append(instance)
        ctx.emit(Ev.CARD_DRAWN, player=player_id, card_instance=instance,
                 card=state.card_defs[instance], reason=reason)
    return drawn


def to_discard(state: GameState, player: PlayerState, instance: int) -> None:
    """手牌 → 弃牌堆，不发事件。用掉一张牌这件事由 card_played / evolved / skill_learned 说明。"""
    player.hand.remove(instance)
    state.discard.append(instance)


def play(ctx, action) -> None:
    """使用一张手牌并结算卡面效果。"""
    state = ctx.state
    player = ctx.player()
    card = ctx.registry.cards[state.card_defs[action.card_instance_id]]  # type: ignore[index]
    unit = state.units[action.unit_id] if action.unit_id is not None else None  # type: ignore[arg-type]
    ctx.source_unit_id = action.unit_id
    to_discard(state, player, action.card_instance_id)  # type: ignore[arg-type]
    ctx.emit(Ev.CARD_PLAYED, player=ctx.actor, card=card.id, card_instance=action.card_instance_id,
             name=card.name, unit_id=action.unit_id, kind=card.kind.name.lower())
    if card.weather is not None:
        environment.set_weather(ctx, card.weather)
    for effect in card.effects:
        _effect(ctx, action, effect, unit)


def _effect(ctx, action, effect, unit: Optional[UnitState]) -> None:
    """卡牌的效果只作用在卡面指定的目标上：单位（回复 HP / EP）、单位所在格（场地）、指定的格（侦察）。"""
    op = effect["op"]
    if op == "heal":
        damage.heal(ctx, unit, int(effect["amount"]), cause="card")
    elif op == "restore_ep":
        combat_effects.restore_ep(ctx, unit, int(effect["amount"]), reason="card")  # type: ignore[arg-type]
    elif op == "field":
        kind = FieldKind[str(effect["kind"]).upper()]
        duration = ctx.registry.ruleset.field_smoke_bomb if kind == FieldKind.SMOKE else None
        environment.set_field(ctx, unit.position, kind, unit.owner, duration=duration)  # type: ignore[arg-type]
    elif op == "scout":
        for tile in action.payload.get("scout_tiles", []):
            result = intel.scout_tile(ctx.state, ctx.actor, int(tile))
            ctx.emit(Ev.SCOUTED, unit_id=unit.id, **result)  # type: ignore[union-attr]


def discard_for_energy(ctx, action) -> None:
    """弃牌转换：弃 1 张手牌（不触发任何效果），指定单位恢复 1 EP。每方每轮一次由校验器把关。"""
    state = ctx.state
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    to_discard(state, ctx.player(), action.card_instance_id)  # type: ignore[arg-type]
    ctx.player().discard_used = True
    ctx.emit(Ev.CARD_DISCARDED, player=ctx.actor, card_instance=action.card_instance_id,
             card=state.card_defs[action.card_instance_id], reason="convert")  # type: ignore[index]
    combat_effects.restore_ep(ctx, unit, int(ctx.registry.ruleset.ep_discard_convert), reason="discard")
