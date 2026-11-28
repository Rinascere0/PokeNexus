"""运行状态（二）：玩家、选秀、部署、对局。

全部是可变的 dataclass，可整体深拷贝。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .enums import ContentKind, GameResult, Phase, VictoryRoute, Weather
from .model_units import IntelRecord, TileState, UnitIntel, UnitState
from .rng import Rng


@dataclass
class PlayerStats(object):
    commands: int = 0
    ap_spent: Dict[str, int] = field(default_factory=dict)     # ActionKind 名 → AP 合计
    action_counts: Dict[str, int] = field(default_factory=dict)  # ActionKind 名 → 次数
    explores: int = 0
    items_found: int = 0
    fragments_found: int = 0
    rifts_found: int = 0
    traps_triggered: int = 0
    awakens: int = 0
    evolves: int = 0
    eviolites: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    heals: int = 0
    intercepts: int = 0
    kills: int = 0
    counters: int = 0
    ai_commands_this_round: int = 0

    def note(self, key: str, amount: int = 1) -> None:
        self.action_counts[key] = self.action_counts.get(key, 0) + amount


@dataclass
class Declaration(object):
    route: VictoryRoute
    declared_round: int
    target_unit_id: Optional[int]
    required_tile_id: Optional[int]


@dataclass
class FusionLink(object):
    link_id: str
    unit_a: int
    unit_b: int
    round_established: int
    last_triggered_round: int = 0       # 最近一次触发的轮次（每轮最多触发一次）
    last_action_id: int = 0             # 最近一次触发所在的事务（火翼：同一技能的每次命中都算一次触发）


@dataclass
class AugmentChoice(object):
    """一次强化选择（第 2/5/8 轮）：候选与已选项。"""
    tier: str
    candidates: List[List[str]]                 # 每个玩家 3 个候选
    chosen: List[Optional[Dict[str, Any]]]      # 每个玩家的选择：{"id", "units"}
    applied: bool = False


@dataclass
class PendingChoice(object):
    kind: str                                   # rift_augment / momentum_move
    decider: int
    context: Dict[str, Any]


@dataclass
class PlayerState(object):
    id: int
    roster_ids: List[int] = field(default_factory=list)
    ap: int = 0
    extra_ap_used: int = 0
    ended: bool = False
    hand: List[int] = field(default_factory=list)         # 卡实例 ID
    fragments: int = 0
    cp: int = 0
    augments: List[str] = field(default_factory=list)
    augment_state: Dict[str, int] = field(default_factory=dict)   # 强化 ID → 计数/标记
    augment_targets: Dict[str, List[int]] = field(default_factory=dict)  # 强化 ID → 指定单位
    fusion: Optional[FusionLink] = None
    link_used: bool = False
    declaration: Optional[Declaration] = None
    free_action_used: bool = False
    discard_used: bool = False
    emergency_wake_used: bool = False
    extra_rift_taken: bool = False
    found_partners: List[int] = field(default_factory=list)
    xp_keys: List[str] = field(default_factory=list)       # 已发放奖励的去重键（保持有序）
    tile_intel: Dict[int, IntelRecord] = field(default_factory=dict)
    unit_intel: Dict[int, UnitIntel] = field(default_factory=dict)   # 敌方单位 ID → 档案
    token_by_unit: Dict[int, str] = field(default_factory=dict)      # 敌方单位 ID → 匿名令牌
    rp_floor: int = 0                                       # 对手可见的己方 RP 下界
    stats: PlayerStats = field(default_factory=PlayerStats)

    def has_augment(self, augment_id: str) -> bool:
        return augment_id in self.augments

    def token(self, unit_id: int) -> Optional[str]:
        return self.token_by_unit.get(unit_id)

    def has_xp_key(self, key: str) -> bool:
        return key in self.xp_keys

    def add_xp_key(self, key: str) -> None:
        if key not in self.xp_keys:
            self.xp_keys.append(key)


@dataclass
class DraftSlot(object):
    unit_id: int
    species_id: str
    is_open: bool
    owner: Optional[int] = None
    pick_index: Optional[int] = None


@dataclass
class DraftState(object):
    slots: List[DraftSlot] = field(default_factory=list)
    index: int = 0            # 已选次数；当前选秀玩家 = draft_order[index]

    def current_player(self, draft_order: List[int]) -> Optional[int]:
        return draft_order[self.index] if self.index < len(draft_order) else None


@dataclass
class DeploySubmission(object):
    initial_unit_id: int
    initial_tile: int
    ambush_unit_id: int
    ambush_tile: int


@dataclass
class DeployState(object):
    submissions: List[Optional[DeploySubmission]] = field(default_factory=list)
    initial_unit_ids: List[Optional[int]] = field(default_factory=list)   # 引擎抽取的初始伙伴
    layout_done: bool = False


@dataclass
class DelayedSkill(object):
    caster_id: int
    target_unit_id: int
    target_tile: int
    skill_id: str
    atk: int
    power: int
    element: Optional[str]          # ElementType 名
    due_round: int
    action_id: int


@dataclass
class MatchResult(object):
    outcome: GameResult = GameResult.ONGOING
    route: Optional[VictoryRoute] = None
    winner: Optional[int] = None
    finished_round: int = 0
    reason: str = ""
    vp: List[Dict[str, int]] = field(default_factory=list)       # 每个玩家的 VP 拆分


@dataclass
class HistoryEntry(object):
    revision: int
    action_id: int
    actor: Optional[int]           # None = 系统事务（轮始/轮末）
    kind: str                      # ActionKind 名或 "SYSTEM"
    action: Optional[Dict[str, Any]]
    hash: str


@dataclass
class LogEntry(object):
    revision: int
    round: int
    text: str                      # 公共记录（不含秘密目标）


@dataclass
class GameState(object):
    schema_version: int = 1
    ruleset_hash: str = ""
    seed: int = 0
    rng: Rng = field(default_factory=Rng)
    revision: int = 0
    action_id: int = 0
    phase: Phase = Phase.DRAFT
    round: int = 0
    priority_player: int = 0
    active_player: int = 0
    intercept_enabled: List[bool] = field(default_factory=lambda: [True, True])  # 玩家规则设置
    draft: DraftState = field(default_factory=DraftState)
    deploy: DeployState = field(default_factory=DeployState)
    players: List[PlayerState] = field(default_factory=list)
    units: List[UnitState] = field(default_factory=list)
    tiles: List[TileState] = field(default_factory=list)
    deck: List[int] = field(default_factory=list)          # 有序卡实例 ID，牌库顶在末尾
    discard: List[int] = field(default_factory=list)
    card_defs: Dict[int, str] = field(default_factory=dict)  # 卡实例 ID → CardDef ID
    map_items: Dict[int, int] = field(default_factory=dict)  # 格 ID → 卡实例 ID（尚未拾取）
    weather: Weather = Weather.NONE
    weather_remaining: int = 0
    delayed: List[DelayedSkill] = field(default_factory=list)
    augment: Optional[AugmentChoice] = None
    pending_choice: Optional[PendingChoice] = None
    result: MatchResult = field(default_factory=MatchResult)
    history: List[HistoryEntry] = field(default_factory=list)   # 不参与状态哈希
    log: List[LogEntry] = field(default_factory=list)           # 公共记录，不参与状态哈希

    # ------------------------------------------------------------------ 便捷查询
    def unit_at(self, tile: int) -> Optional[UnitState]:
        """该格上的激活单位；没有则 None。"""
        occupant = self.tiles[tile].occupant_id
        return self.units[occupant] if occupant is not None else None

    def dormant_at(self, tile: int) -> Optional[UnitState]:
        """该格内容里的休眠单位；没有则 None。"""
        content = self.tiles[tile]
        if content.content_kind == ContentKind.DORMANT_UNIT and content.content_payload is not None:
            return self.units[content.content_payload]
        return None

    def active_units(self, player: int) -> List[UnitState]:
        return [u for u in self.units if u.owner == player and u.is_active]

    def defeated_count(self, player: int) -> int:
        return sum(1 for u in self.units if u.owner == player and u.is_defeated)
