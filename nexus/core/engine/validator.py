"""行动校验：**(PlayerView, GameAction) 的纯函数**。

不接收 GameState，只读行动者自己的投影——所以合法命令集合、预览、错误码
在结构上不可能泄露隐藏信息（T09）。真值只在执行阶段读取。

尚未实现的行动（卡牌、成长、强化、融合、宣言……）一律拒绝并返回 NOT_IMPLEMENTED，
不会出现在合法命令里。每完成一个里程碑就把对应种类加入 ENABLED。
"""

from typing import Any, Dict

from ..actions import GameAction, ValidationResult
from ..data.registry import DataRegistry
from ..enums import ActionKind, Phase
from .validator_rules import validate_action, validate_deploy, validate_draft

ENABLED = frozenset((
    ActionKind.DRAFT_PICK, ActionKind.DEPLOY, ActionKind.MOVE, ActionKind.SCOUT,
    ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE, ActionKind.AWAKEN, ActionKind.DRAW,
    ActionKind.CHARGE, ActionKind.GUARD, ActionKind.END,
    ActionKind.BASIC_ATTACK, ActionKind.SKILL,                 # M2
))

_ALL_KINDS = frozenset(ActionKind)


def validate(view: Dict[str, Any], rules: DataRegistry, action: GameAction) -> ValidationResult:
    meta = view["meta"]
    if action.actor_player != meta["viewer"]:
        return ValidationResult.reject("NOT_YOUR_TURN")
    if action.expected_revision != meta["revision"]:
        return ValidationResult.reject("STALE_REVISION")
    phase = meta["phase"]
    if phase == Phase.DRAFT.name:
        return validate_draft(view, rules, action)
    if phase == Phase.DEPLOY.name:
        return validate_deploy(view, rules, action)
    if phase != Phase.ACTION.name:
        if phase in (Phase.PENDING_CHOICE.name, Phase.AUGMENT_CHOICE.name) \
                and action.kind == ActionKind.CHOOSE:
            return ValidationResult.reject("NOT_IMPLEMENTED")
        return ValidationResult.reject("WRONG_PHASE")
    if action.kind not in ENABLED:
        return ValidationResult.reject("NOT_IMPLEMENTED" if action.kind in _ALL_KINDS else "MALFORMED_ACTION")
    if action.actor_player != meta["active_player"]:
        return ValidationResult.reject("NOT_YOUR_TURN")
    if view["you"]["ended"]:
        return ValidationResult.reject("WRONG_PHASE")
    return validate_action(view, rules, action)
