"""行动校验：**(PlayerView, GameAction) 的纯函数**。

不接收 GameState，只读行动者自己的投影——所以合法命令集合、预览、错误码
在结构上不可能泄露隐藏信息（T09）。真值只在执行阶段读取。

尚未接入执行器的行动一律拒绝并返回 NOT_IMPLEMENTED，不会出现在合法命令里
（``ENABLED`` 是已经实现的行动种类）。

阶段：
- 选秀 / 部署：各自的校验
- 强化选择（第 2/5/8 轮开始）：双方各提交一次 CHOOSE
- 待选择（裂隙强化、战斗惯性的免费移动）：只有决策者能提交 CHOOSE
- 行动：必须是当前行动者，且尚未结束轮次
"""

from typing import Any, Dict

from ..actions import GameAction, ValidationResult
from ..data.registry import DataRegistry
from ..enums import ActionKind, Phase
from .validator_meta import validate_choose
from .validator_rules import validate_action, validate_deploy, validate_draft

ENABLED = frozenset((
    ActionKind.DRAFT_PICK, ActionKind.DEPLOY, ActionKind.MOVE, ActionKind.SCOUT,
    ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE, ActionKind.AWAKEN, ActionKind.DRAW,
    ActionKind.CHARGE, ActionKind.GUARD, ActionKind.END,
    ActionKind.BASIC_ATTACK, ActionKind.SKILL,                 # M2
    ActionKind.PLAY_CARD, ActionKind.LEARN, ActionKind.EVOLVE, ActionKind.UNEQUIP_EVIOLITE,
    ActionKind.SPECIALIZE, ActionKind.DISCARD_FOR_ENERGY,      # M3：卡牌与成长
    ActionKind.CLAIM, ActionKind.LINK, ActionKind.DECLARE, ActionKind.EMERGENCY_WAKE,
    ActionKind.CHOOSE,                                         # M3：控制、融合、胜利、紧急唤醒、选择
))

_ALL_KINDS = frozenset(ActionKind)
_CHOICE_PHASES = (Phase.PENDING_CHOICE.name, Phase.AUGMENT_CHOICE.name)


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
    if phase in _CHOICE_PHASES:
        if action.kind != ActionKind.CHOOSE:
            return ValidationResult.reject("WRONG_PHASE")
        if action.kind not in ENABLED:
            return ValidationResult.reject("NOT_IMPLEMENTED")
        if phase == Phase.PENDING_CHOICE.name and meta["decider"] != action.actor_player:
            return ValidationResult.reject("NOT_YOUR_TURN")   # 只有决策者能提交
        return validate_choose(view, rules, action)
    if phase != Phase.ACTION.name:
        return ValidationResult.reject("WRONG_PHASE")
    if action.kind not in ENABLED:
        return ValidationResult.reject("NOT_IMPLEMENTED" if action.kind in _ALL_KINDS else "MALFORMED_ACTION")
    if action.actor_player != meta["active_player"]:
        return ValidationResult.reject("NOT_YOUR_TURN")
    if view["you"]["ended"]:
        return ValidationResult.reject("WRONG_PHASE")
    return validate_action(view, rules, action)
