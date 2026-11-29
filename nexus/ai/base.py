"""AI 的输入与接口。

AI 能拿到的只有三样东西：该玩家自己的投影（PlayerView）、公开定义（DataRegistry）、
当前全部合法命令及其费用（由引擎按同一份投影算出）。没有 GameState，没有对手的私有信息。
"""

from typing import Any, Dict, List

from ..core.actions import CommandOption, GameAction
from ..core.data.registry import DataRegistry


class AgentContext(object):
    """一次决策可用的全部信息。"""
    __slots__ = ("view", "defs", "options")

    def __init__(self, view: Dict[str, Any], defs: DataRegistry,
                 options: List[CommandOption]) -> None:
        self.view = view
        self.defs = defs
        self.options = options

    @property
    def player(self) -> int:
        return int(self.view["meta"]["viewer"])

    @property
    def phase(self) -> str:
        return str(self.view["meta"]["phase"])


class IGameAgent(object):
    """任意阶段（选秀 / 部署 / 对局 / 选择）都走 ``decide``。"""

    def decide(self, context: AgentContext) -> GameAction:
        raise NotImplementedError
