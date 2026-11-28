"""强化（规则书 §7.1；设计 04C §3）：三选一的流程、裂隙、对局中的触发点。

- 第 2 / 5 / 8 轮开始进入 AUGMENT_CHOICE：按玩家 0、1 的顺序，从对应池（普通 / 高级 / 终局）
  里洗牌取 3 个本方尚未拥有的作为候选
- 裂隙：普通池 + 高级池里本方尚未拥有的，洗牌取 3；每方每局至多一次额外强化
- 候选生成消耗游戏 RNG（state.rng）；校验、预览、合法命令枚举不消耗
- 选择通过 CHOOSE 提交：route = "augment" / "rift" / "momentum"，
  choice_ids = [强化 ID, "unit:<单位ID>"…]（放弃或跳过时为 ["skip"]）

"每轮首次"以**玩家**为范围：标记存于 PlayerState.augment_state，轮始清零
（空无之中是跨轮累计，不清零）。未触发的效果不对对手公开。
选中即结算的效果在 augment_apply.py，受击/反击/伤害类触发在 augment_hooks.py。
"""

from typing import Any, Callable, Dict, List

from ..constants import neighbors
from ..enums import Phase
from ..events import Ev
from ..model_game import AugmentChoice, GameState, PendingChoice, PlayerState
from ..model_units import UnitState
from . import board, cards, growth, intel

#: 选中即结算的效果：强化 ID → (ctx, player, unit_ids) -> None
ON_CHOOSE = {}  # type: Dict[str, Callable]
#: 没有即时效果、靠费用计算或钩子在对局中生效的强化
PASSIVE = frozenset((
    "sixth_sense", "void_within", "nimble_steps", "resource_recycle", "grass_ambush",
    "first_strike", "mutual_support", "little_giant", "counter_balance", "weather_cycle",
    "battle_momentum", "omniscience", "hold_ground", "energy_surge",
))

MOMENTUM = "momentum_move"
RIFT = "rift_augment"


def on_choose(augment_id: str) -> Callable:
    def wrap(func: Callable) -> Callable:
        ON_CHOOSE[augment_id] = func
        return func
    return wrap


def fresh(player: PlayerState, augment_id: str) -> bool:
    """已拥有该强化，且本轮尚未触发过。"""
    return player.has_augment(augment_id) and int(player.augment_state.get(augment_id, 0)) == 0


def mark(player: PlayerState, augment_id: str) -> None:
    player.augment_state[augment_id] = int(player.augment_state.get(augment_id, 0)) + 1


def sample(state: GameState, pool, count: int) -> List[str]:
    """从候选池里无放回地洗牌取出 count 个（不足则全给）。只有池非空才消耗 RNG。"""
    pool = sorted(pool)
    return state.rng.sample(pool, min(count, len(pool))) if pool else []


def brief(registry, augment_id: str) -> Dict[str, Any]:
    augment = registry.augments[augment_id]
    return {"id": augment.id, "name": augment.name, "tier": augment.tier,
            "designate": augment.designate, "desc": augment.desc}


def apply_chosen(ctx, player_id: int, augment_id: str, unit_ids: List[int]) -> None:
    player = ctx.state.players[player_id]
    player.augments.append(augment_id)
    handler = ON_CHOOSE.get(augment_id)
    if handler is not None:
        handler(ctx, player, unit_ids)


# ------------------------------------------------------------------ 第 2 / 5 / 8 轮的三选一
def open_round_choice(ctx) -> None:
    state = ctx.state
    registry = ctx.registry
    rules = registry.ruleset
    tier = str(rules.augment_tiers[list(rules.augment_rounds).index(state.round)])
    candidates = []  # type: List[List[str]]
    for player in state.players:                      # 按玩家 0、1 的顺序各自洗牌
        picked = sample(state, [a for a in registry.augment_ids_by_tier[tier] if a not in player.augments],
                        int(rules.augment_candidates))
        candidates.append(picked)
        ctx.emit(Ev.AUGMENT_CANDIDATES, player=player.id, tier=tier,
                 candidates=[brief(registry, a) for a in picked])
    state.augment = AugmentChoice(tier=tier, candidates=candidates, chosen=[None, None])
    state.phase = Phase.AUGMENT_CHOICE
    state.active_player = 0


def record_choice(ctx, player_id: int, augment_id: str, unit_ids: List[int]) -> None:
    """登记一名玩家的秘密选择；双方都选完后按玩家 ID 顺序应用，回到行动阶段。"""
    state = ctx.state
    choice = state.augment  # type: AugmentChoice
    choice.chosen[player_id] = {"id": augment_id, "units": list(unit_ids)}
    ctx.emit(Ev.AUGMENT_CHOSEN, player=player_id, augment=augment_id, units=list(unit_ids),
             name=ctx.registry.augments[augment_id].name)
    if any(item is None for item in choice.chosen):
        state.active_player = next(p.id for p in state.players if choice.chosen[p.id] is None)
        return
    for player in state.players:
        picked = choice.chosen[player.id]  # type: Dict[str, Any]
        apply_chosen(ctx, player.id, picked["id"], picked["units"])
    choice.applied = True
    state.augment = None
    state.phase = Phase.ACTION
    state.active_player = state.priority_player


# ------------------------------------------------------------------ 裂隙
def open_rift(ctx, unit: UnitState, tile: int) -> None:
    """探索到裂隙：本方还没拿过额外强化且还有候选 → 三选一；否则改得 1 碎片。"""
    state = ctx.state
    registry = ctx.registry
    player = ctx.player()
    state.tiles[tile].clear_content(unit.owner)
    intel.note_tile_hit(state, unit.owner, tile)
    growth.note_resource(ctx, unit, tile)
    player.stats.explores += 1
    player.stats.rifts_found += 1
    ctx.emit(Ev.EXPLORED, content="rift", cleared=True, unit_id=unit.id, tile=tile)
    pool = [a for tier in ("normal", "advanced") for a in registry.augment_ids_by_tier[tier]
            if a not in player.augments]
    candidates = [] if player.extra_rift_taken else sample(
        state, pool, int(registry.ruleset.augment_candidates))
    if not candidates:
        player.fragments += 1
        ctx.emit(Ev.FRAGMENT_GAINED, amount=1, unit_id=unit.id, tile=tile, reason="rift")
        return
    player.extra_rift_taken = True
    state.pending_choice = PendingChoice(kind=RIFT, decider=unit.owner,
                                         context={"tile": tile, "candidates": candidates})
    ctx.emit(Ev.RIFT_OPENED, unit_id=unit.id, tile=tile, player=unit.owner,
             candidates=[brief(registry, a) for a in candidates])


# ------------------------------------------------------------------ 战斗惯性：击倒后的免费移动
def open_momentum(ctx, unit_id) -> None:
    """事务收尾：本事务里完成了"本轮首次击倒"（见 augment_hooks.on_knockout）且击倒者仍然存活激活
    → 交给玩家选择移到相邻哪一格。``unit_id`` 为 None 表示本事务没有这样的击倒。"""
    state = ctx.state
    if unit_id is None:
        return
    unit = state.units[unit_id]
    if not unit.is_active or unit.position is None or state.pending_choice is not None:
        return
    options = [tile for tile in sorted(neighbors(unit.position))  # type: ignore[arg-type]
               if state.tiles[tile].cleared and state.tiles[tile].occupant_id is None
               and board.unit_can_stand(unit, state.tiles[tile])]
    if not options:
        return
    state.pending_choice = PendingChoice(kind=MOMENTUM, decider=unit.owner,
                                         context={"unit_id": unit.id, "options": options})
    ctx.emit(Ev.CHOICE_REQUIRED, player=unit.owner, choice=MOMENTUM, unit_id=unit.id, options=options)


def after_command(ctx, counted: bool, unit_id) -> None:
    """一条命令执行完毕：共同进退——本轮第 3 只不同单位完成首次主动行动后 AP +1（每轮一次）。"""
    if unit_id is None or not counted:
        return
    player = ctx.player()
    unit = ctx.state.units[unit_id]
    if not player.has_augment("mutual_support") or int(player.augment_state.get("mutual_support_done", 0)):
        return
    if unit.is_active and unit.active_action_count == 1:
        mark(player, "mutual_support")                # 本轮已完成首次主动行动的不同单位数
    rules = ctx.registry.ruleset
    if int(player.augment_state.get("mutual_support", 0)) >= 3 and player.extra_ap_used < rules.max_extra_ap:
        player.augment_state["mutual_support_done"] = 1
        player.extra_ap_used += 1
        player.ap += 1
        ctx.emit(Ev.AP_GAINED, player=player.id, amount=1, ap=player.ap, reason="mutual_support")


# ------------------------------------------------------------------ 对局中的触发点
def note_void_cleared(ctx, player: PlayerState) -> None:
    """空无之中：本人首次清理一个空格。每累计 2 个免费抽 1 张（满手或牌库空则跳过）。"""
    if not player.has_augment("void_within"):
        return
    mark(player, "void_within")
    if int(player.augment_state["void_within"]) % 2 == 0:
        cards.draw_cards(ctx, player.id, 1, reason="void_within")


def note_consumable(ctx, player: PlayerState) -> None:
    """资源回收：成功使用普通消耗道具后，本方本轮首次 → +1 碎片。"""
    if fresh(player, "resource_recycle"):
        mark(player, "resource_recycle")
        player.fragments += 1
        ctx.emit(Ev.FRAGMENT_GAINED, amount=1, player=player.id, reason="resource_recycle")


def note_weather(ctx, player: PlayerState) -> None:
    """天气循环：本方本轮首次主动改变天气 → 免费抽 1 张。"""
    if fresh(player, "weather_cycle"):
        mark(player, "weather_cycle")
        cards.draw_cards(ctx, player.id, 1, reason="weather_cycle")
