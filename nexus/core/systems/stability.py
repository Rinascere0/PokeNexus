"""稳定性重算：位置、生命、激活状态每次变化之后立即调用。

两件事的先后不能颠倒——宣言的维持条件依赖"稳定控制"：
1. 清掉不再稳定的控制（claim_owner 只在 CLAIM 时设置，之后只减不增）
2. 取消失效的胜利宣言（事务内任一时刻失败即取消，即使该事务后重新满足）

调用点：移动的每一步、推动、冰面融化后的迁移、唤醒（含被击唤醒、紧急唤醒）、击倒。
"""

from . import control, victory


def settle(ctx) -> None:
    control.settle(ctx)
    victory.cancel_broken(ctx)
