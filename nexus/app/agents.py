"""对局参与者的装配：人类由界面喂命令；AI 由 ``AgentRunner`` 逐条要命令。

``AgentRunner`` 不含任何决策逻辑，只负责"轮到 AI 时，过一小会儿向控制器要一条命令"。
默认的调度器是 Qt 的单发定时器（用到时才导入 Qt，所以无界面的测试与批量工具不会拉起 Qt）；
测试里可以注入自己的调度器，立即执行。每执行完一条命令调用一次 ``after_step``（界面借此刷新）。
"""

from typing import Callable, Optional

from .match_controller import ControllerState, MatchController

Scheduler = Callable[[int, Callable[[], None]], None]


class HumanAgent(object):
    """人类玩家：没有 ``decide``，命令由界面经 ``MatchController.submit`` 提交。"""
    name = "人类"


def qt_schedule(delay_ms: int, callback: Callable[[], None]) -> None:
    """默认调度器：在界面线程上延迟 delay_ms 毫秒执行。"""
    from PyQt5.QtCore import QTimer
    QTimer.singleShot(delay_ms, callback)


class AgentRunner(object):
    def __init__(self, controller: MatchController, schedule: Scheduler = qt_schedule,
                 delay_ms: int = 350, after_step: Optional[Callable[[], None]] = None) -> None:
        self.controller = controller
        self.schedule = schedule
        self.delay_ms = int(delay_ms)
        self.after_step = after_step
        self.waiting = False

    def wake(self) -> None:
        """每次控制器状态变化之后调用一次：轮到 AI 且没有在等，就排一次决策。"""
        if self.waiting or self.controller.state != ControllerState.AI_TURN:
            return
        self.waiting = True
        self.schedule(self.delay_ms, self._fire)

    def _fire(self) -> None:
        self.waiting = False
        if self.controller.state == ControllerState.AI_TURN:   # 排队期间对局可能已经不在等 AI 了
            self._step()

    def step_now(self) -> None:
        """不等延迟，立刻让 AI 走一步（动画关闭时、测试里用）。"""
        if not self.waiting and self.controller.state == ControllerState.AI_TURN:
            self._step()

    def _step(self) -> None:
        self.controller.ai_step()
        if self.after_step is not None:
            self.after_step()


def agent_name(controller: MatchController, player: int) -> str:
    return "AI" if player in controller.agents else HumanAgent.name
