"""事件模型。

规则执行时产生 ``GameEvent``（真值，含全部细节），只留在 core 内部。
每个事务结束后，``engine.projection`` 把它们按观看者过滤成 ``ViewerEvent``，
界面与 AI 只接收 ViewerEvent。事件都带来源标记，防止递归触发。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class GameEvent(object):
    seq: int                                  # 事务内序号，从 1 起
    kind: str
    actor: int                                # 行动玩家
    origin_action_id: int
    source_unit_id: Optional[int] = None
    is_reaction: bool = False                 # 反击 / 拦截 / 警戒
    is_chain: bool = False                    # 元素连锁 / 强化触发的派生效果
    data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ViewerEvent(object):
    """给某个观看者看的事件：已过滤的字段 + 中文可读文本。"""
    kind: str
    text: str
    data: Dict[str, Any] = field(default_factory=dict)
    revision: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "text": self.text, "data": self.data, "revision": self.revision}


class Ev(object):
    """事件类型常量。"""

    # 流程
    ACTION_STARTED = "action_started"
    PHASE_CHANGED = "phase_changed"
    ROUND_STARTED = "round_started"
    ROUND_ENDED = "round_ended"
    GAME_FINISHED = "game_finished"
    CHOICE_REQUIRED = "choice_required"
    # 费用
    AP_SPENT = "ap_spent"
    EP_SPENT = "ep_spent"
    AP_GAINED = "ap_gained"
    EP_RESTORED = "ep_restored"
    # 移动
    MOVED = "moved"
    MOVE_STOPPED = "move_stopped"
    COLLISION_REVEALED = "collision_revealed"
    PUSHED = "pushed"
    # 情报
    SCOUTED = "scouted"
    EXPLORED = "explored"
    TILE_CLEARED = "tile_cleared"
    # 拾取
    ITEM_GAINED = "item_gained"
    FRAGMENT_GAINED = "fragment_gained"
    RIFT_OPENED = "rift_opened"
    TRAP_IDENTIFIED = "trap_identified"
    TRAP_DISARMED = "trap_disarmed"
    TRAP_TRIGGERED = "trap_triggered"
    # 单位
    UNIT_AWAKENED = "unit_awakened"
    EMERGENCY_AWAKEN = "emergency_awaken"
    UNIT_KNOCKED_OUT = "unit_knocked_out"
    HP_CHANGED = "hp_changed"
    SHIELD_GAINED = "shield_gained"
    STATUS_APPLIED = "status_applied"
    STATUS_EXPIRED = "status_expired"
    # 战斗
    ATTACK_LAUNCHED = "attack_launched"
    DAMAGE = "damage"
    DAMAGE_BLOCKED = "damage_blocked"
    INTERCEPTED = "intercepted"
    COUNTER_ATTACKED = "counter_attacked"
    VIGILANCE_TRIGGERED = "vigilance_triggered"
    CHAIN_CONDUCTED = "chain_conducted"
    # 环境
    WEATHER_CHANGED = "weather_changed"
    FIELD_CREATED = "field_created"
    FIELD_EXPIRED = "field_expired"
    MOVE_BONUS = "move_bonus"
    # 成长
    XP_GAINED = "xp_gained"
    RP_GAINED = "rp_gained"
    EVOLVED = "evolved"
    SPECIALIZED = "specialized"
    EVIOLITE_EQUIPPED = "eviolite_equipped"
    EVIOLITE_REMOVED = "eviolite_removed"
    SKILL_LEARNED = "skill_learned"
    SKILL_FORGOTTEN = "skill_forgotten"
    # 卡牌
    CARD_DRAWN = "card_drawn"
    CARD_PLAYED = "card_played"
    CARD_DISCARDED = "card_discarded"
    # 强化 / 融合
    AUGMENT_CANDIDATES = "augment_candidates"
    AUGMENT_CHOSEN = "augment_chosen"
    AUGMENT_TRIGGERED = "augment_triggered"
    LINK_ESTABLISHED = "link_established"
    LINK_TRIGGERED = "link_triggered"
    # 控制与胜利
    CLAIM_SET = "claim_set"
    CLAIM_LOST = "claim_lost"
    CP_GAINED = "cp_gained"
    DECLARATION_MADE = "declaration_made"
    DECLARATION_CANCELLED = "declaration_cancelled"
    DECLARATION_COMPLETED = "declaration_completed"
    # 延迟
    DELAYED_CAST = "delayed_cast"
    DELAYED_RESOLVED = "delayed_resolved"
    DELAYED_MISSED = "delayed_missed"

    ALL = ()  # 由下方填充


Ev.ALL = tuple(sorted(k for k in dir(Ev) if k.isupper() and k != "ALL"))
