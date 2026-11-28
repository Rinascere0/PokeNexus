# 02 · 状态模型

坐标 `x,y ∈ [0,8]`，`y=0` 为第 1 行，`x=0` 为 A 列；格 ID = `y*9 + x`。邻接次序固定 **上、左、右、下**，即 `(0,-1) (-1,0) (+1,0) (0,+1)`。凡未显式指定的目标，一律按格 ID 升序，再按单位 ID 升序。单位 ID 由选秀槽位决定（0–11），进化不改变。玩家 0 = 蓝方（A，上方，核心 E1），玩家 1 = 红方（B，下方，核心 E9）。

## 1. 枚举（`nexus/core/enums.py`，全部 `IntEnum`，序列化写名字）

| 枚举 | 成员 |
|---|---|
| `Phase` | `DRAFT` `DEPLOY` `ROUND_START` `AUGMENT_CHOICE` `ACTION` `PENDING_CHOICE` `ROUND_END` `FINISHED` |
| `Terrain` | `PLAIN` `GRASS` `HIGH` `WATER` `BRIDGE` `RELIC` `CORE` `WALL` |
| `ContentKind` | `NONE` `EMPTY` `DORMANT_UNIT` `ITEM` `FRAGMENT` `VOLTORB` `DECOY` `RIFT` |
| `IntelLevel` | `L0` `L1` `L2` `L3` |
| `UnitLife` | `DORMANT` `ACTIVE` `DEFEATED` |
| `ActionKind` | `DRAFT_PICK` `DEPLOY` `MOVE` `SCOUT` `EXPLORE` `MOVE_EXPLORE` `AWAKEN` `EMERGENCY_WAKE` `BASIC_ATTACK` `SKILL` `DRAW` `PLAY_CARD` `LEARN` `CHARGE` `EVOLVE` `UNEQUIP_EVIOLITE` `SPECIALIZE` `CLAIM` `GUARD` `DISCARD_FOR_ENERGY` `LINK` `DECLARE` `END` `CHOOSE`（共 24 种） |
| `MovementType` | `LAND` `WATER_WALK`（水行）`FLY` `PHASE`（穿墙） |
| `ElementType` | `NORMAL` `FIRE` `WATER` `ELECTRIC` `GRASS` `ICE` `FIGHTING` `POISON` `GROUND` `FLYING` `PSYCHIC` `BUG` `ROCK` `GHOST` `DRAGON` `DARK` `STEEL` `FAIRY` |
| `Role` | `SPEED` `ATTACK` `DEFENSE` `BALANCED` `TECHNIQUE` `SUPPORT` |
| `StatusKind` | `BURN` `POISON` `ELECTRIFIED` `BIND` `FREEZE` `SLEEP` `TAUNT` `WEAKEN` `MARK` `LEECH` `PROTECT` |
| `FieldKind` | `NONE` `FIRE` `WET` `GRASS` `SMOKE` `ICE` |
| `Weather` | `NONE` `RAIN` `SUN` |
| `SkillShape` | `SELF` `MELEE` `LINE` `BLAST` `TARGET` `AREA` `GLOBAL` |
| `Projectile` | `NONE`（遇首个单位停）`PIERCING`（贯穿） |
| `ContributionKind`（位掩码） | `EXPLORE=1` `BATTLE=2` `GROWTH=4` `CONTROL=8` `SUPPORT=16` |
| `VictoryRoute` | `ACE`（王牌觉醒）`RESONANCE`（团队共鸣）`HEGEMONY`（遗迹霸权）`SUPPRESSION`（战场压制）`ANNIHILATION`（全灭） |
| `PartnerKind` | `INITIAL` `AMBUSH` `REGIONAL` `CENTRAL` |
| `GameResult` | `ONGOING` `WIN_P0` `WIN_P1` `DRAW` |

## 2. 运行状态（`nexus/core/model.py`，`@dataclass`，可深拷贝）

### GameState

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` `ruleset_hash` `seed` | int / str | 建局即定 |
| `rng` | `RngState` | PCG32 的 state + inc |
| `revision` | int | 每个被接受的事务 +1 |
| `action_id` | int | 与 revision 同步递增，事件溯源用 |
| `phase` `round` | Phase / int | 初始 `DRAFT`、`round=0` |
| `priority_player` `active_player` | int | 先手、当前行动者 |
| `draft` | `DraftState` | `order: List[int]`（12 项）、`index`、`slots: List[DraftSlot]` |
| `deploy` | `DeployState` | 两方各自的部署提交与"已提交"标记 |
| `players` | List[PlayerState] ×2 | |
| `units` | List[UnitState] ×12 | 下标即单位 ID |
| `tiles` | List[TileState] ×81 | 下标即格 ID |
| `deck` `discard` | List[int] | 有序卡实例 ID；弃牌不洗回 |
| `map_items` | Dict[int, int] | 尚在地图上的道具实例：格 ID → 卡实例 ID（拾取后删除） |
| `weather` `weather_remaining` | Weather / int | 剩余轮末次数 |
| `delayed` | List[DelayedSkill] | 预知未来等待队列 |
| `intercept_enabled` | `List[bool]` | 每个玩家的规则设置"自动拦截"是否开启（默认开；切换入口在 M4） |
| `card_defs` | `Dict[int, str]` | 卡实例 ID → 卡 ID；牌库、手牌、弃牌、地图道具共用一套编号 |
| `augment` | `Optional[AugmentChoice]` | 第 2 / 5 / 8 轮的三选一：`tier`、`candidates`（每方一组）、`chosen`（每方的 `{id, units}` 或 None）、`applied`；只在 `AUGMENT_CHOICE` 阶段存在 |
| `pending_choice` | `Optional[PendingChoice]` | `kind`（`rift_augment` / `momentum_move`）、`decider`、`context`；只在 `PENDING_CHOICE` 阶段存在 |
| `result` | `MatchResult` | `outcome`、`route`、`winner`、`finished_round`、`reason`（`RITUAL`、`ANNIHILATION`、`FINAL_VP` 等）、`vp`（每方的拆分，含合计 `total`） |
| `history` | List[HistoryEntry] | 已接受的命令及其结果哈希；**不参与状态哈希** |
| `log` | List[LogEntry] | 公共记录（轮次、行动类型、控制、宣言、击倒数） |

### PlayerState

| 字段 | 说明 |
|---|---|
| `id` `roster_ids` | 玩家编号；六只单位 ID（按选秀顺序） |
| `ap` `extra_ap_used` | 本轮 AP；本轮已获得的额外 AP（上限 2） |
| `ended` | 本轮是否已结束 |
| `hand` `fragments` | 手牌（卡实例 ID）、碎片数 |
| `cp` | 控制积分 |
| `augments` | List[str] 已获得强化 ID |
| `augment_state` | `Dict[str, int]` 每个强化的计数或标记（"本方本轮首次"是否已用、空无之中跨轮累计的清理数）；轮始清零，空无之中除外 |
| `augment_targets` | `Dict[str, List[int]]` 需要指定单位的强化（孤高王者、最终共鸣）→ 指定的单位 ID |
| `fusion` | `Optional[FusionLink]`：`link_id` `unit_a` `unit_b` `round_established` `last_triggered_round` `last_action_id`（火翼：同一技能的每次命中算同一次触发） |
| `link_used` | 本局是否已建立过链接 |
| `declaration` | Optional[Declaration]：`route` `declared_round` `target_unit_id` `required_tile_id` |
| `free_action_used` `discard_used` | 本轮标记 |
| `emergency_wake_used` `extra_rift_taken` | 本局标记 |
| `found_partners` | List[int] 已找到的己方伙伴单位 ID（用于 VP） |
| `xp_keys` | 已发放 XP/RP 的去重键集合（见 `04_B` 第 5 节），以排序后的字符串列表存储 |
| `tile_intel` | `Dict[int, IntelRecord]` 私人情报 |
| `unit_intel` | `Dict[int, UnitIntel]` 对每个敌方单位的档案，键为敌方单位 ID；身份是否已知、已知面板、技能、辉石、最后位置都在档案里 |
| `token_by_unit` | `Dict[int, str]` 敌方单位 ID → 匿名令牌（`"T1"`、`"T2"`…，私人；投影只输出令牌） |
| `rp_floor` | **己方** RP 中对手合法可见的部分（即对手投影里的 `rp_floor`）：击倒 +2、对方已知身份时的进化 +1、遗迹占领 +1（R-15） |
| `stats` | `PlayerStats` 统计用计数（各类 AP 消耗、探索收益、唤醒数等） |

### UnitState

| 字段 | 说明 |
|---|---|
| `id` `owner` | |
| `species_id` `base_species_id` `stage` | 当前形态；基础形态；进化阶段 0/1/2（伊布分支为 1） |
| `types` `role` `movement` | 当前属性/定位/移动类型（进化可改变，存当前值） |
| `partner_kind` | `INITIAL` `AMBUSH` `REGIONAL` `CENTRAL` |
| `life` `position` | `DORMANT` 单位存在于格 `content` 中；`DEFEATED` 的 `position=None` |
| `located` | 拥有者是否已定位这只（休眠）伙伴；未定位时投影里它的位置为 None |
| `hp` `max_hp` `atk` `arm` `mov` | 当前面板 |
| `ep` `max_ep` | 休眠时 EP=0 |
| `xp` `rp` `contributions` | 成长值、共鸣值、贡献类别位掩码 |
| `skills` | List[str] |
| `skill_exclusive` | List[bool] 与 `skills` 对齐，进化专属技能为 True |
| `eviolite` `eviolite_removed_round` | 是否装备辉石；本轮解除则记录轮次 |
| `specialized` `specialization` | 是否已专精；`"atk"` / `"arm"` / `"ep"` |
| `active_action_count` `damage_action_count` `reaction_used` | 本轮计数 |
| `acted_this_round` | 派生：`active_action_count > 0`（先发制人用） |
| `vigilance` | bool 警戒是否已布置 |
| `statuses` | List[StatusInstance]：`kind` `source_unit_id` `remaining` |
| `control_immunity_until` | int：冰冻/睡眠免疫到第几轮结束（0 表示无） |
| `shield` `movement_bonus` | 护盾（轮末清零）；下次移动加成（本轮） |
| `exposed` | bool：因主动伤害而暴露位置与身份，至其下次主动移动或轮末 |
| `fire_hit_this_round` | bool：火焰本回合已伤过 |
| `preemptible_hit_done` | bool：先发制人对该单位已触发 |
| `hold_ground_used` | bool：坚守阵地本回合已触发 |
| `resource_xp_this_round` | bool：本回合已拿过一次资源 XP |
| `heal_remainder` `intercept_remainder` | 0–2 的余量，跨轮保留 |
| `heal_rp_this_round` `intercept_rp_this_round` | bool |
| `relic_contributions` | List[int] 已领取共鸣贡献的遗迹格 ID |
| `evolved_round` | 最近一次进化的轮次 |
| `last_active_move_action` | 最近一次**主动移动**的事务号（"暴露至其下次主动移动"用；战斗惯性的免费移动不更新它） |

### TileState

| 字段 | 说明 |
|---|---|
| `terrain` | Terrain |
| `content_kind` `content_payload` | `DORMANT_UNIT` 的 payload 为单位 ID；`ITEM` 为卡实例 ID；其余为 None |
| `occupant_id` | 激活单位 ID 或 None（**只有激活单位**占用此字段） |
| `cleared` | bool，公开：该格已确认可自由通行（空、或资源已取走、或陷阱已拆除） |
| `cleared_by` | 是谁把它清理的（空无之中等"本人首次清理"用） |
| `field` `field_owner` `field_remaining` | 局部场地、施加者、剩余轮末次数 |
| `claim_owner` | Optional[int]：控制归属；每次位置/生命变化后重算，不满足即清除 |

初始化：桥、遗迹、核心、水域为 `content=None`；其余格为 `EMPTY`（暗格，尚未清理的空格）。资源只能放在 `EMPTY` 且地形为平地/草丛/高台的格。

### 情报记录

```python
@dataclass
class IntelRecord:          # 每个玩家对每个格
    tile_id: int
    level: IntelLevel
    content_kind: Optional[ContentKind]   # L2+：类别快照；陷阱一律记 VOLTORB 表示"危险"
    content_payload: Optional[int]        # L3：单位 ID / 卡实例 ID
    trap_type: Optional[ContentKind]      # L3：VOLTORB / DECOY（具体是哪一种陷阱）
    observed_revision: int                # 快照对应的事务号；过期不自动更新
    contacted: bool                       # 危险已接触（可再次探索拆除）
    clue: Optional[str]                   # 最近一次侦察时的线索快照（不随真值变化）
    unit_token: Optional[str]             # 格里是敌方休眠单位时：它在本人视角下的匿名令牌

@dataclass
class UnitIntel:            # 每个玩家对每个敌方单位（按敌方单位 ID 存在 PlayerState.unit_intel）
    unit_id: int
    level: IntelLevel
    species_known: bool
    last_position: Optional[int]           # 最后已知位置，不代表当前位置
    last_seen_revision: int
    current_visible: bool
    stats: Optional[UnitStatsSnapshot]     # L3：species_id、types、role、movement、面板、skills、eviolite
    skills: List[str]
    eviolite_known: bool
    eviolite: bool
```

## 3. 命令与结果（`nexus/core/actions.py`）

```python
@dataclass
class GameAction:
    actor_player: int
    expected_revision: int
    kind: ActionKind
    unit_id: Optional[int] = None          # 行动单位
    target_tile: Optional[int] = None      # 目标格 / 直线终点 / 区域中心
    target_unit: Optional[Union[int, str]] = None   # 己方单位用 int；敌方用匿名令牌 str
    path: List[int] = field(default_factory=list)   # 移动路径（不含起点）
    skill_id: Optional[str] = None
    card_instance_id: Optional[int] = None
    route: Optional[str] = None            # 宣言路线 / 进化目标 / 专精项 / 链接 ID / 选择类别（augment / rift / momentum）
    choice_ids: List[str] = field(default_factory=list)  # 随命令提交的预先选择
    payload: Dict[str, Any] = field(default_factory=dict)  # Draft/Deploy 的提交内容；探测仪的 scout_tiles；CHOOSE 必须为空

@dataclass
class Cost:                                # 预览、校验、扣费共用同一次计算
    ap: int
    ep: int
    base_ap: int
    fatigue_ap: int
    is_free: bool                          # 被强化降到 0 AP，占用"每轮一次免费主动行动"
    counts_fatigue: bool                   # 是否增加单位的主动行动计数
    ep_discounts: List[str]                # 用到的 EP 减免来源
    notes: List[str]                       # 给玩家看的费用说明

@dataclass
class ActionResult:                        # 实际字段
    accepted: bool
    error_code: Optional[str]
    revision: int
    events: List[ViewerEvent]              # 行动者视角（含私密）；别的玩家用 engine.events_for(player) 取
    next_phase: Phase
    next_actor: int
    state_hash: str
```

命令**不携带**伤害、费用、随机结果、内容真值。重复或过期的 `expected_revision` 直接拒绝。

## 4. 投影（`nexus/core/engine/projection.py`）

`PlayerView` 是只含基础类型、`dict`、`list` 的不可变快照（`to_dict()` 可直接 `json.dumps`，T09 比较的就是这个序列化结果）：

| 区块 | 内容 | 来源 |
|---|---|---|
| `meta` | `viewer` `revision` `phase` `round` `priority_player` `active_player` `draft_player` `decider` `intercept_enabled` `ruleset_hash` `vision_range` `scout_range` `max_extra_ap` `hand_limit` | 公共 |
| `you` | AP、额外 AP 已用、是否结束、手牌（实例、卡 ID、名称、AP、类别）、碎片、CP、强化列表 / 计数 / 指定单位、链接、宣言、各一次性标记、已找到的伙伴、能否紧急唤醒 | 私有（完整） |
| `opponent` | AP、是否结束、手牌数、CP、宣言、已击倒数、RP 公开下界、强化的**数量**、是否已建立链接（类型要到首次触发之后才给出）、阵容（明牌 / 暗牌） | 公共 |
| `tiles[81]` | 地形；`cleared`；场地；`claim_owner`；`occupant`（己方单位 ID / 敌方令牌 / None）；私人情报（等级、线索文本、类别快照） | 公共 + 私人情报 |
| `own_units` | 己方全部单位：位置（仅当自己知道时非空——未找到的休眠伙伴位置为 None）、面板、状态、技能、装备、计数 | 私有 |
| `enemy_units` | 令牌列表：是否可见、当前位置（可见时）、最后已知位置、是否已揭示身份、已知面板/技能 | 私人档案 |
| `cards` | 牌库剩余数、弃牌堆（公开的卡 ID 列表）；地图上已知未拾取的道具在 `tiles[].intel.item` 里 | 公共 + 私人 |
| `world` | 天气及剩余、与观看者有关的预知未来记录（己方单位给 ID，敌方给令牌） | 公共 + 私人 |
| `augment` | 三选一：`tier`、**自己的**候选（含说明文字）、自己的选择、对手是否已选 | 私有；只在 `AUGMENT_CHOICE` 阶段非空 |
| `pending` | 待选择：`kind` 与候选（裂隙的强化 / 战斗惯性的可选格） | 私有；只有决策者本人看得到 |
| `draft` / `deploy` / `result` | 选秀、部署（各自阶段）；对局结果（含 VP 拆分，只在 `FINISHED` 阶段非空） | 公共 + 私人 |

投影函数只读取：GameState 中**公共**的部分 + 该玩家的 `PlayerState` 私有字段。它**绝不**读取其他玩家的私有字段，也绝不读取"该玩家尚未获知的格内容"。己方未找到的休眠伙伴：单位条目存在（玩家知道自己的阵容名单与身份——选秀结果自己知道），但 `position=None`、`life=DORMANT`，界面显示为"未找到"。

**匿名令牌**：敌方单位第一次进入该玩家视野时分配 `T{n}`（n 递增）。令牌与真实 ID 的映射只在 `token_by_unit` 里，投影不输出映射；界面与 AI 用令牌指代目标。敌方单位的真实 ID 只有在身份已揭示（L3）之后才随投影输出（宣言目标等公开信息以公开单位 ID 给出）。

## 5. 序列化与哈希（`serialization.py` / `hashing.py`）

- `to_dict()`：枚举写 `name`；`Optional` 写 `None`；元组写列表；字典键转字符串；集合与字典按 `sorted()` 输出。
- 状态哈希：`sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))`。**排除** `history`、`log`、上一事务的临时事件。包含 `seed`、`rng`。
- 下面两条是 M4 存档 / 回放的**设计，尚未实现**。现已具备的基础：任意时刻的状态（包括两个选择阶段的中间）都能无损往返（`state_to_dict` / `state_from_dict`），每个事务后的哈希稳定。
- 存档 = `{schema_version, ruleset_hash, engine_version, state, history}`。`history` 保存全部已接受命令，便于回放与"继续对局"。
- 回放 = `{schema_version, ruleset_hash, seed, options, commands[], hashes[]}`；`hashes[i]` 是第 i 个命令后的状态哈希。
