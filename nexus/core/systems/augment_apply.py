"""选中即结算的强化效果（规则书 §7.1）。

由 augments.record_choice（第 2/5/8 轮）与裂隙选择在应用时调用，按玩家 ID 顺序。
没有即时效果的强化见 augment_hooks.py（受击、反击、击倒）与 costs.py / viewutil.py（费用与射程）。
"""

from ..enums import ContributionKind
from . import augments, damage, growth


@augments.on_choose("energy_reserve")
def _energy_reserve(ctx, player, unit_ids) -> None:
    """能量储备：本方所有单位 EP 上限 +1（含此后激活者）。当前 EP 不变。"""
    for unit in ctx.state.units:
        if unit.owner == player.id and not unit.is_defeated:
            unit.max_ep += 1


@augments.on_choose("last_stand")
def _last_stand(ctx, player, unit_ids) -> None:
    """背水一战：存活激活单位 ≤ 2 → 全部回复 3 HP，否则回复 1。"""
    units = ctx.state.active_units(player.id)
    for unit in units:
        damage.heal(ctx, unit, 3 if len(units) <= 2 else 1, cause="last_stand")


@augments.on_choose("final_resonance")
def _final_resonance(ctx, player, unit_ids) -> None:
    """最终共鸣：指定的两只存活激活单位各 +1 RP（成长类）。"""
    player.augment_targets["final_resonance"] = list(unit_ids)
    for unit_id in unit_ids:
        unit = ctx.state.units[unit_id]
        growth.gain(ctx.state, unit, rp=1, contribution=ContributionKind.GROWTH,
                    source="final_resonance", events=ctx)


@augments.on_choose("lone_monarch")
def _lone_monarch(ctx, player, unit_ids) -> None:
    """孤高王者：记下指定单位；它的每轮第三次主动行动不加疲劳（见 engine/costs.py）。"""
    player.augment_targets["lone_monarch"] = list(unit_ids)
