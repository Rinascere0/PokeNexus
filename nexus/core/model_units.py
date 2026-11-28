"""运行状态（一）：单位、格、情报记录。

全部是可变的 dataclass，可整体深拷贝。规则相关字段一律用 list/dict/int/str，
不用 tuple/set——序列化与哈希需要稳定的顺序。
"""

from dataclasses import dataclass, field
from typing import Any, List, Optional

from .enums import (
    ContentKind,
    ContributionKind,
    ElementType,
    FieldKind,
    IntelLevel,
    MovementType,
    PartnerKind,
    Role,
    StatusKind,
    Terrain,
    UnitLife,
)


@dataclass
class StatusInstance(object):
    kind: StatusKind
    source_unit_id: Optional[int]
    remaining: int              # 剩余轮末次数，≥ 1


@dataclass
class UnitState(object):
    id: int
    owner: int
    species_id: str
    base_species_id: str
    types: List[ElementType]
    role: Role
    movement: MovementType
    hp: int = 1
    max_hp: int = 1
    atk: int = 0
    arm: int = 0
    mov: int = 1
    ep: int = 0
    max_ep: int = 0
    xp: int = 0
    rp: int = 0
    contributions: int = 0      # ContributionKind 位掩码
    stage: int = 0
    partner_kind: PartnerKind = PartnerKind.INITIAL
    life: UnitLife = UnitLife.DORMANT
    position: Optional[int] = None
    located: bool = False       # 拥有者是否知道这只（休眠）伙伴的位置
    skills: List[str] = field(default_factory=list)
    skill_exclusive: List[bool] = field(default_factory=list)
    eviolite: bool = False
    eviolite_removed_round: int = 0
    specialized: bool = False
    specialization: Optional[str] = None
    active_action_count: int = 0
    damage_action_count: int = 0
    reaction_used: bool = False
    vigilance: bool = False
    statuses: List[StatusInstance] = field(default_factory=list)
    control_immunity_until: int = 0      # 冰冻/睡眠免疫到第几轮结束；0 = 无
    shield: int = 0
    movement_bonus: int = 0
    exposed: bool = False
    fire_hit_this_round: bool = False
    preemptible_hit_done: bool = False
    hold_ground_used: bool = False
    resource_xp_this_round: bool = False
    heal_remainder: int = 0
    intercept_remainder: int = 0
    heal_rp_this_round: bool = False
    intercept_rp_this_round: bool = False
    relic_contributions: List[int] = field(default_factory=list)
    evolved_round: int = 0
    last_active_move_action: int = 0     # 最近一次主动移动的 action_id（暴露判定用）

    # ---- 状态查询
    @property
    def is_active(self) -> bool:
        return self.life == UnitLife.ACTIVE

    @property
    def is_dormant(self) -> bool:
        return self.life == UnitLife.DORMANT

    @property
    def is_defeated(self) -> bool:
        return self.life == UnitLife.DEFEATED

    @property
    def effective_mov(self) -> int:
        """当前可移动格数：MOV + 移动加成 − 束缚，最低 1。"""
        value = self.mov + self.movement_bonus
        if self.has_status(StatusKind.BIND):
            value -= 1
        return max(1, value)

    def has_status(self, kind: StatusKind) -> bool:
        return any(s.kind == kind for s in self.statuses)

    def get_status(self, kind: StatusKind) -> Optional[StatusInstance]:
        for inst in self.statuses:
            if inst.kind == kind:
                return inst
        return None

    def can_act(self) -> bool:
        """能否主动行动：激活、存活，且不在睡眠/冰冻（冰冻只禁移动，见 can_move）。"""
        return self.is_active and not self.has_status(StatusKind.SLEEP)

    def can_move(self) -> bool:
        return self.can_act() and not self.has_status(StatusKind.FREEZE)

    def add_contribution(self, kind: ContributionKind) -> None:
        self.contributions |= int(kind)

    def contribution_count(self) -> int:
        return bin(self.contributions).count("1")


@dataclass
class TileState(object):
    terrain: Terrain
    content_kind: ContentKind = ContentKind.NONE
    content_payload: Optional[int] = None     # DORMANT_UNIT → 单位 ID；ITEM → 卡实例 ID
    occupant_id: Optional[int] = None         # 只有激活单位占用
    cleared: bool = True                      # 公开：已确认可自由通行
    cleared_by: Optional[int] = None          # 是谁把它清理的（空无之中等"本人首次清理"用）
    field: FieldKind = FieldKind.NONE
    field_owner: Optional[int] = None
    field_remaining: Any = None               # 轮末次数；"round_end" 表示本轮末
    claim_owner: Optional[int] = None

    def set_content(self, kind: ContentKind, payload: Optional[int] = None) -> None:
        self.content_kind = kind
        self.content_payload = payload
        self.cleared = (kind == ContentKind.NONE)

    def clear_content(self, by: Optional[int] = None) -> None:
        """清理：内容清空并公开可通行。``by`` 记录是谁清理的。"""
        if self.content_kind != ContentKind.NONE:
            self.cleared_by = by
        self.set_content(ContentKind.NONE, None)

    def is_special(self) -> bool:
        """桥、遗迹、核心、水域：没有隐藏内容。"""
        return self.terrain in (Terrain.WATER, Terrain.BRIDGE, Terrain.RELIC, Terrain.CORE)


@dataclass
class IntelRecord(object):
    """某个玩家对某个格的私人情报。"""
    tile_id: int
    level: IntelLevel = IntelLevel.L0
    content_kind: Optional[ContentKind] = None    # L2+ 的类别快照；陷阱统一记 VOLTORB 表示"危险"
    content_payload: Optional[int] = None         # L3：单位 ID / 卡实例 ID / 真实陷阱种类编码
    trap_type: Optional[ContentKind] = None       # L3：VOLTORB / DECOY
    observed_revision: int = 0
    contacted: bool = False
    clue: Optional[str] = None                  # 最近一次侦察时的线索快照（不随真值变化）
    unit_token: Optional[str] = None            # 格里是敌方休眠单位时：它在本人视角下的匿名令牌


@dataclass
class UnitStatsSnapshot(object):
    """玩家已知的某个敌方单位面板（L3 快照）。"""
    species_id: str
    types: List[ElementType]
    role: Role
    movement: MovementType
    hp: int
    max_hp: int
    atk: int
    arm: int
    mov: int
    skills: List[str]
    eviolite: bool


@dataclass
class UnitIntel(object):
    """某个玩家对某个敌方单位的档案；按敌方单位 ID 存在 PlayerState.unit_intel，令牌见 token_by_unit。"""
    unit_id: int
    level: IntelLevel = IntelLevel.L0
    species_known: bool = False
    last_position: Optional[int] = None
    last_seen_revision: int = 0
    current_visible: bool = False
    stats: Optional[UnitStatsSnapshot] = None
    skills: List[str] = field(default_factory=list)
    eviolite_known: bool = False
    eviolite: bool = False
