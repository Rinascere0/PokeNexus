"""事务上下文：一次被接受的命令（或系统步骤）执行期间的可变环境。

所有系统函数都通过它读写状态、发出事件，保证每个事件都带来源标记
（origin_action_id / source_unit_id / is_reaction / is_chain），防止递归触发。
"""

from typing import Any, List, Optional

from ..data.registry import DataRegistry
from ..events import GameEvent
from ..model_game import GameState, PlayerState


class RuleOverflow(Exception):
    """单次事务的效果队列超过上限：整个事务回滚。"""


class RuleError(Exception):
    """规则无法继续执行。``code`` 是公开错误码，``message`` 只进开发者日志。"""

    def __init__(self, code: str, message: str = "") -> None:
        Exception.__init__(self, message or code)
        self.code = code
        self.message = message


class RuleContext(object):
    __slots__ = ("state", "registry", "actor", "action_id", "kind", "events",
                 "source_unit_id", "is_reaction", "is_chain", "momentum_unit_id")

    def __init__(self, state: GameState, registry: DataRegistry, actor: int,
                 action_id: int, kind: str) -> None:
        self.state = state
        self.registry = registry
        self.actor = actor
        self.action_id = action_id
        self.kind = kind
        self.events = []  # type: List[GameEvent]
        self.source_unit_id = None  # type: Optional[int]
        self.is_reaction = False
        self.is_chain = False
        self.momentum_unit_id = None   # type: Optional[int]  # 本事务里刚完成"本轮首次击倒"的单位（战斗惯性）

    def player(self) -> PlayerState:
        return self.state.players[self.actor]

    def emit(self, event_kind: str, **data: Any) -> GameEvent:
        """发出一个事件。第一个位置参数是事件类型，其余都是事件数据。"""
        cap = int(self.registry.ruleset.event_cap)
        if len(self.events) >= cap:
            raise RuleOverflow("单个事务的事件数超过上限 %d（kind=%s）" % (cap, self.kind))
        event = GameEvent(
            seq=len(self.events) + 1, kind=event_kind, actor=self.actor,
            origin_action_id=self.action_id, source_unit_id=self.source_unit_id,
            is_reaction=self.is_reaction, is_chain=self.is_chain, data=data,
        )
        self.events.append(event)
        return event
