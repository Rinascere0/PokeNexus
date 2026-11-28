"""卡牌（M1 部分：抽牌）。牌库、手牌、弃牌的完整逻辑在 M3 补充。

- 牌库 ``state.deck`` 有序，牌库顶在列表末尾（pop）
- 免费抽牌在手满或牌库空时跳过，且不移除牌库顶
"""

from typing import List

from ..events import Ev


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
