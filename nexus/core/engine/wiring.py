"""装配：把各子系统挂到引擎的钩子上。

规则子系统（systems）互相独立、不知道引擎的存在；引擎在导入时调用一次 ``install()``。
每个里程碑在这里追加自己的钩子，顺序就是结算顺序。
"""

from ..systems import combat_delayed, environment, reaction, status
from . import handlers, round_system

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
    # 轮末：异常与场地结算 → 异常持续时间递减 → 天气与场地持续时间递减（控制、CP、胜负在 M3 追加）
    round_system.ROUND_END_TICKS[:] = [status.round_end_tick, status.round_end_expire, environment.round_end]
