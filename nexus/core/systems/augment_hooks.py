"""对局中触发的强化效果。装配见 engine/wiring.py，各钩子的调用时机见对应子系统。

- 草木皆兵 / 坚守阵地：直接攻击命中前（damage.PRE_HIT_HOOKS），受击前先拿到护盾
- 先发制人：伤害结算（damage.DAMAGE_BONUS_HOOKS），只加在这一次命中上
- 攻守转换：普通反击结算后（reaction.COUNTER_HOOKS），拦截与警戒不算
- 战斗惯性：击倒之后（damage.KNOCKOUT_HOOKS）登记，事务收尾时由引擎调用 augments.open_momentum
"""

from ..enums import Phase, Terrain
from ..events import Ev
from . import augments, combat_effects


def triggered(ctx, player, augment_id: str, unit_id=None) -> None:
    """强化发动。只给拥有者看（未触发的效果不公开；发动后的实际结果仍按各自事件的可见性走）。"""
    ctx.emit(Ev.AUGMENT_TRIGGERED, player=player.id, augment=augment_id,
             name=ctx.registry.augments[augment_id].name, unit_id=unit_id)


def pre_hit(ctx, attacker, target) -> None:
    if not target.is_active or target.position is None:
        return
    state = ctx.state
    player = state.players[target.owner]
    terrain = state.tiles[target.position].terrain
    if terrain == Terrain.GRASS and augments.fresh(player, "grass_ambush"):
        augments.mark(player, "grass_ambush")
        triggered(ctx, player, "grass_ambush", target.id)
        combat_effects.add_shield(ctx, target, 1)
    if terrain == Terrain.RELIC and player.has_augment("hold_ground") and not target.hold_ground_used:
        target.hold_ground_used = True                       # 每个单位每轮一次
        triggered(ctx, player, "hold_ground", target.id)
        combat_effects.add_shield(ctx, target, 1)


def damage_bonus(ctx, attacker, target, spec) -> int:
    """先发制人：本方本轮首次对"本轮未主动行动过"的敌人命中，这一次的伤害 +1。"""
    player = ctx.state.players[attacker.owner]
    if target.owner == attacker.owner or target.active_action_count > 0 or not augments.fresh(
            player, "first_strike"):
        return 0
    augments.mark(player, "first_strike")
    triggered(ctx, player, "first_strike", attacker.id)
    return 1


def after_counter(ctx, counter_user, target) -> None:
    player = ctx.state.players[counter_user.owner]
    if augments.fresh(player, "counter_balance"):
        augments.mark(player, "counter_balance")
        triggered(ctx, player, "counter_balance", counter_user.id)
        combat_effects.restore_ep(ctx, counter_user, 1, reason="counter_balance")


def on_knockout(ctx, victim, killer) -> None:
    """战斗惯性：本方本轮首次击倒敌方单位。只在行动阶段的击倒才算（延迟技能与轮末环境不算）。"""
    state = ctx.state
    if killer is None or victim.owner == killer.owner or state.phase != Phase.ACTION:
        return
    player = state.players[killer.owner]
    if player.has_augment("battle_momentum") and augments.fresh(player, "battle_momentum"):
        augments.mark(player, "battle_momentum")
        ctx.momentum_unit_id = killer.id
