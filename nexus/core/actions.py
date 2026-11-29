"""命令、校验结果、事务结果。

命令**不携带**伤害、费用、随机结果或内容真值；这些全部由引擎计算。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union

from .enums import ActionKind, Phase
from .events import ViewerEvent


@dataclass
class GameAction(object):
    actor_player: int
    expected_revision: int
    kind: ActionKind
    unit_id: Optional[int] = None                  # 行动单位
    target_tile: Optional[int] = None              # 目标格 / 直线终点 / 区域中心
    target_unit: Optional[Union[int, str]] = None  # 己方或已揭示敌方的单位 ID；身份未知的敌人用令牌
    path: List[int] = field(default_factory=list)  # 移动路径（不含起点）
    skill_id: Optional[str] = None
    card_instance_id: Optional[int] = None
    route: Optional[str] = None                    # 宣言路线 / 进化目标 / 专精项 / 链接 ID / 选择类别
    choice_ids: List[str] = field(default_factory=list)   # 随命令提交的预先选择
    payload: Dict[str, Any] = field(default_factory=dict)  # 仅 DRAFT_PICK / DEPLOY / CHOOSE 使用

    def to_dict(self) -> Dict[str, Any]:
        return {
            "actor_player": self.actor_player,
            "expected_revision": self.expected_revision,
            "kind": self.kind.name,
            "unit_id": self.unit_id,
            "target_tile": self.target_tile,
            "target_unit": self.target_unit,
            "path": list(self.path),
            "skill_id": self.skill_id,
            "card_instance_id": self.card_instance_id,
            "route": self.route,
            "choice_ids": list(self.choice_ids),
            "payload": dict(self.payload),
        }

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "GameAction":
        return cls(
            actor_player=int(raw["actor_player"]),
            expected_revision=int(raw["expected_revision"]),
            kind=ActionKind[str(raw["kind"])],
            unit_id=raw.get("unit_id"),
            target_tile=raw.get("target_tile"),
            target_unit=raw.get("target_unit"),
            path=list(raw.get("path", [])),
            skill_id=raw.get("skill_id"),
            card_instance_id=raw.get("card_instance_id"),
            route=raw.get("route"),
            choice_ids=list(raw.get("choice_ids", [])),
            payload=dict(raw.get("payload", {})),
        )

    def sort_key(self):
        """稳定的排序键：候选生成与 AI 平分时使用。"""
        target_unit = self.target_unit
        unit_key = (-1 if target_unit is None else
                    (0, int(target_unit)) if isinstance(target_unit, int) else (1, str(target_unit)))
        return (int(self.kind), -1 if self.unit_id is None else self.unit_id,
                -1 if self.target_tile is None else self.target_tile,
                self.skill_id or "", -1 if self.card_instance_id is None else self.card_instance_id,
                "" if self.route is None else self.route, unit_key, tuple(self.path), tuple(self.choice_ids))


@dataclass
class Cost(object):
    """一条命令的最终费用（预览、校验、扣费共用同一次计算）。"""
    ap: int = 0
    ep: int = 0
    base_ap: int = 0
    fatigue_ap: int = 0
    is_free: bool = False            # 被强化降为 0 AP，占用"每轮一次免费主动行动"
    counts_fatigue: bool = False     # 是否增加单位的主动行动计数
    ep_discounts: List[str] = field(default_factory=list)   # 用到的 EP 减免来源
    notes: List[str] = field(default_factory=list)          # 给玩家看的费用说明


@dataclass
class ValidationResult(object):
    accepted: bool
    error_code: Optional[str] = None
    cost: Optional[Cost] = None
    preview: Dict[str, Any] = field(default_factory=dict)   # 已知信息预览（伤害估计、风险提示等）

    @classmethod
    def reject(cls, error_code: str) -> "ValidationResult":
        return cls(accepted=False, error_code=error_code)

    @classmethod
    def accept(cls, cost: Optional[Cost] = None, preview: Optional[Dict[str, Any]] = None
               ) -> "ValidationResult":
        return cls(accepted=True, cost=cost or Cost(), preview=preview or {})


@dataclass
class CommandOption(object):
    """一条合法命令及其最终费用（含疲劳与减免）。

    界面列按钮、AI 打分都用它：费用就是校验时算出来的那一次，不必再算一遍。
    """
    action: GameAction
    cost: Cost = field(default_factory=Cost)

    @property
    def ap(self) -> int:
        return int(self.cost.ap)

    def to_dict(self) -> Dict[str, Any]:
        return {"action": self.action.to_dict(), "ap": self.cost.ap, "ep": self.cost.ep,
                "fatigue_ap": self.cost.fatigue_ap, "is_free": self.cost.is_free,
                "counts_fatigue": self.cost.counts_fatigue, "notes": list(self.cost.notes)}


@dataclass
class ActionResult(object):
    accepted: bool
    error_code: Optional[str] = None
    revision: int = 0
    events: List[ViewerEvent] = field(default_factory=list)     # 行动者视角（含私密）
    next_phase: Phase = Phase.ACTION
    next_actor: int = 0
    state_hash: str = ""

    @classmethod
    def rejected(cls, error_code: str, revision: int) -> "ActionResult":
        return cls(accepted=False, error_code=error_code, revision=revision)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "accepted": self.accepted,
            "error_code": self.error_code,
            "revision": self.revision,
            "events": [e.to_dict() for e in self.events],
            "next_phase": self.next_phase.name,
            "next_actor": self.next_actor,
            "state_hash": self.state_hash,
        }
