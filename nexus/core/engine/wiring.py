"""装配：把各子系统挂到引擎的钩子上。

规则子系统（systems）互相独立、不知道引擎的存在；引擎在导入时调用一次 ``install()``。
每个里程碑在这里追加自己的钩子，顺序就是结算顺序。
"""

from ..systems import augment_apply  # noqa: F401  (导入即注册"选中即结算"的强化效果)
from ..systems import augment_hooks, combat_delayed, damage, environment, fusion, growth, reaction, status
from . import handlers, round_system
from . import handlers_choice, handlers_systems  # noqa: F401  (导入即注册执行器)

_INSTALLED = False


def install() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    # 单位每进入一格：先警戒反击（可能击倒移动者），再火焰伤害
    handlers.MOVE_HOOKS[:] = [reaction.on_enter_tile, environment.on_enter_tile]
    # 轮始：重置与抽牌之后，结算到期的延迟技能
    round_system.ROUND_START_HOOKS[:] = [combat_delayed.resolve_delayed]
    # 轮末：异常与场地结算 → 异常持续时间递减 → 天气与场地持续时间递减（之后由 end_round 做控制与胜负）
    round_system.ROUND_END_TICKS[:] = [status.round_end_tick, status.round_end_expire, environment.round_end]
    # 直接受击前：草木皆兵、坚守阵地的护盾（先拿护盾，再结算这一击）
    damage.PRE_HIT_HOOKS[:] = [augment_hooks.pre_hit]
    # 伤害加成：先发制人（单次命中）、火翼（火方每轮首次火技能）
    damage.DAMAGE_BONUS_HOOKS[:] = [augment_hooks.damage_bonus, fusion.damage_bonus]
    # 治疗之后：支援类 RP 余量、精神网络
    damage.HEAL_HOOKS[:] = [growth.note_heal, fusion.after_heal]
    # 击倒之后：战斗惯性登记（事务收尾时由引擎生成待选择）
    damage.KNOCKOUT_HOOKS[:] = [augment_hooks.on_knockout]
    # 反应之后：攻守转换（仅普通反击）、攻守相济（仅拦截）
    reaction.COUNTER_HOOKS[:] = [augment_hooks.after_counter]
    reaction.INTERCEPT_HOOKS[:] = [fusion.after_intercept]
    # 元素连锁：导电网络替代普通传导
    environment.CONDUCTION_HOOKS[:] = [fusion.conduction]
    # 取得 XP 之后：共同成长
    growth.XP_HOOKS[:] = [fusion.after_xp]
