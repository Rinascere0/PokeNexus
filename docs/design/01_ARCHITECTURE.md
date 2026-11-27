# 01 · 架构与工程结构

## 1. 分层

```
┌─────────────────────────────────────────────────────────────┐
│ presentation (PyQt5)   仅依赖 PlayerView / ViewerEvent / 命令  │
├─────────────────────────────────────────────────────────────┤
│ ai                     仅依赖 PlayerView + PublicDefinitions  │
├─────────────────────────────────────────────────────────────┤
│ app                    MatchController · agents · save · replay│
├─────────────────────────────────────────────────────────────┤
│ core (纯 Python)       model · systems · engine · data · rng   │
└─────────────────────────────────────────────────────────────┘
```

依赖只能向下。`core` 不知道 Qt、不知道界面、不知道 AI 的存在。`app` 是唯一能同时接触 `GameState`（真值）与 `PlayerView`（投影）的层：它把命令送进引擎，把投影发给界面与 AI。

**关键设计决定：校验只看投影。** `ActionValidator.validate(view, action)` 是 `(PlayerView, GameAction) -> ValidationResult` 的纯函数，不接收 `GameState`。这样"合法命令集合 / 预览 / 错误码不泄露隐藏信息"（T09）由构造保证，而不是靠逐条排查。真值只在 `execute` 阶段被读取，用于结算未知内容（例如移动途中撞上隐藏敌人）。

## 2. 目录结构

```
PokeNexus/
├─ run.py                         # 启动入口
├─ requirements.txt
├─ README.md  CHANGELOG.md  TEST_REPORT.md
├─ docs/                          # 规则书、规格书、本设计集、开发计划
├─ nexus/
│  ├─ __init__.py                 # __version__
│  ├─ __main__.py                 # python -m nexus
│  ├─ core/
│  │  ├─ enums.py                 # Phase / Terrain / ContentKind / IntelLevel / UnitLife / ActionKind / ...
│  │  ├─ constants.py             # 尺寸 9、方向、邻接次序、玩家数
│  │  ├─ events.py                # GameEvent、事件类型常量
│  │  ├─ actions.py               # GameAction、ActionResult、PendingChoice、ValidationResult
│  │  ├─ model.py                 # GameState / PlayerState / UnitState / TileState / 情报记录
│  │  ├─ rng.py                   # PCG32
│  │  ├─ data/
│  │  │  ├─ defs.py               # SpeciesDef / SkillDef / CardDef / AugmentDef / FusionDef / Ruleset
│  │  │  ├─ registry.py           # DataRegistry：加载、校验、rulesetHash
│  │  │  └─ json/                 # 9 个数据文件（见 03）
│  │  ├─ systems/                 # 规则子系统（无状态函数 + 显式传入 state）
│  │  │  ├─ board.py              # 地形通行性、邻接、BFS 可达
│  │  │  ├─ visibility.py         # 视野重算
│  │  │  ├─ intel.py              # 情报等级、线索、观察更新
│  │  │  ├─ movement.py           # 路径执行（含隐藏碰撞停止）
│  │  │  ├─ targeting.py          # 形状解析、命中快照
│  │  │  ├─ effects.py            # 效果执行器（数据驱动 op → 函数）
│  │  │  ├─ damage.py             # 伤害公式、属性修正、护盾/守住
│  │  │  ├─ reaction.py           # 反击、拦截、警戒
│  │  │  ├─ status.py             # 异常状态
│  │  │  ├─ environment.py        # 天气、局部场地、元素连锁
│  │  │  ├─ growth.py             # XP/RP、进化、辉石、专精、学技能
│  │  │  ├─ cards.py              # 牌库、手牌、弃牌
│  │  │  ├─ augments.py           # 强化候选与触发钩子
│  │  │  ├─ fusion.py             # 融合链接
│  │  │  ├─ control.py            # 遗迹/核心控制、CP
│  │  │  └─ victory.py            # 宣言、全灭、VP 评分
│  │  ├─ engine/
│  │  │  ├─ setup.py              # 建局：选秀状态、部署校验、地图自动布局
│  │  │  ├─ costs.py              # AP/疲劳/EP/减免计算
│  │  │  ├─ validator.py          # 合法命令枚举 + 单命令校验（纯投影）
│  │  │  ├─ preview.py            # 已知信息预览（伤害、费用）
│  │  │  ├─ handlers.py           # ActionKind → 执行函数 的注册表
│  │  │  ├─ round_system.py       # RoundStart / AugmentChoice / RoundEnd
│  │  │  ├─ rules_engine.py       # 门面：事务、切换行动者、历史
│  │  │  ├─ projection.py         # PlayerView / SpectatorView
│  │  │  ├─ invariants.py         # 事务后断言
│  │  │  ├─ hashing.py            # 稳定序列化 + SHA256
│  │  │  └─ serialization.py      # 存档/回放的 dict ⇄ 对象
│  │  └─ stats.py                 # 对局统计聚合
│  ├─ app/
│  │  ├─ match_controller.py      # 驱动阶段、调用 agent、产出界面可消费的更新
│  │  ├─ agents.py                # IGameAgent、HumanAgent（由界面喂命令）、AgentRunner
│  │  ├─ save_service.py          # 原子写、加载校验
│  │  └─ replay_service.py        # 重放并校验哈希
│  ├─ ai/
│  │  ├─ candidates.py            # 由 PlayerView 生成候选命令
│  │  ├─ evaluator.py             # 效用评分
│  │  └─ rule_agent.py            # RuleAgent
│  └─ presentation/
│     ├─ app.py  main_window.py
│     ├─ assets.py                # 素材加载与缓存（条带图、图标、特效）
│     ├─ theme.py                 # 颜色、字体、样式表
│     ├─ view_model.py            # PlayerView → 界面模型
│     ├─ animator.py              # 事件队列 → 动画播放
│     ├─ board/                   # board_view.py、tile_painter.py、unit_sprite.py、overlay.py
│     ├─ panels/                  # unit_panel.py、hand_view.py、log_view.py、hud.py、victory_panel.py、intel_panel.py
│     └─ screens/                 # main_menu.py、draft_screen.py、deploy_screen.py、battle_screen.py、handoff_screen.py、result_screen.py
├─ tools/
│  ├─ build_assets.py             # 从素材库抽取需要的图到 assets/
│  ├─ validate_data.py            # 独立的数据校验 CLI
│  ├─ ai_batch.py                 # 无界面批量对局 → CSV
│  └─ replay_cli.py               # 命令行回放校验
├─ assets/                        # 由 build_assets.py 生成，纳入版本管理（体积小）
├─ tests/                         # 见 DEVELOPMENT_PLAN 第 5 节
├─ saves/  replays/               # 运行期生成
```

## 3. 模块职责与关键接口

```python
# nexus/core/engine/rules_engine.py
class RulesEngine:
    @classmethod
    def new_game(cls, registry: DataRegistry, seed: int, options: GameOptions) -> "RulesEngine"
    @classmethod
    def from_dict(cls, registry: DataRegistry, data: dict) -> "RulesEngine"

    def view_for(self, player: int) -> PlayerView          # 给界面、AI、校验器
    def spectator_view(self) -> SpectatorView              # 仅 Finished 后允许
    def legal_commands(self, player: int) -> List[GameAction]
    def preview(self, player: int, action: GameAction) -> ActionPreview
    def apply(self, action: GameAction) -> ActionResult   # 唯一改变状态的入口
    def state_hash(self) -> str
    def to_dict(self) -> dict
```

| 层 | 类/模块 | 职责 | 不许做 |
|---|---|---|---|
| core.data | `DataRegistry` | 读 9 个 JSON、校验、冻结为只读定义、计算 `rulesetHash` | 含任何运行状态 |
| core.engine | `RulesEngine` | 事务边界、revision、历史、行动者切换、阶段推进 | 被 Qt 调用 |
| core.engine | `validator.py` | `legal_commands(view)` 与 `validate(view, action)` | 读取 `GameState` |
| core.engine | `projection.py` | 由公共状态 + 玩家私有知识构造 `PlayerView` | 输出任何玩家不该知道的字段 |
| core.engine | `handlers.py` | 24 种 `ActionKind` 的执行函数，签名统一 `(ctx, action) -> None`，效果经 `ctx.emit(...)` 入队 | 直接改界面或写日志 |
| core.systems | `*.py` | 纯函数或以 `state` 为首参的小类 | 持有跨事务缓存 |
| app | `MatchController` | 推进阶段；Action 阶段向当前 agent 要命令并 `apply`；处理 `PendingChoice`；广播更新 | 自行解释规则 |
| app | `IGameAgent` | `decide(view, defs) -> GameAction`；`choose(view, pending) -> choice` | 访问引擎真值 |
| ai | `RuleAgent` | 候选生成 + 效用评分 + 稳定排序 | 使用 `random`、读 `GameState` |

**上下文对象 `RuleContext`**（每个事务新建一次）承载：`state`、`registry`、`rng`、`events`（效果队列）、`origin`（actionId / sourceUnitId / isReaction / isChain）、`actor`。所有系统函数通过它读写状态并发出事件，保证事件都带来源标记。

## 4. 阶段状态机

```
Draft ──12 次选择──▶ Deploy ──双方提交部署──▶ (round=1) RoundStart
                                                       │
            ┌──────────────────────────────────────────┘
            ▼
       RoundStart ──round∈{2,5,8}──▶ AugmentChoice ──双方选定──▶ Action
            │ 否则                                                       │
            └──────────────────────────────────────────────────────▶ Action
                                                                            │
                                               PendingChoice ◀───────────┤ 需要运行期选择
                                                     │ 决策者提交 Choose  │
                                                     └──────────────────▶ Action
                                                                            │ 双方 ended
                                                                            ▼
                                                                       RoundEnd
                                                                     │           │
                                                            产生胜者 ▼           ▼ round<12
                                                                 Finished    RoundStart(round+1)
                                                                          round==12 且无胜者 ▶ 终局评分 ▶ Finished
```

`Draft` / `Deploy` 阶段的动作也走 `RulesEngine.apply`（`ActionKind.DRAFT_PICK`、`DEPLOY`），进入同一个历史与哈希链，回放才能从零复现整局。`Deploy` 中两方独立提交，**双方都提交后**才用 RNG 生成剩余地图并进入 `round=1`。初始 `round=0`。

## 5. 单个命令的事务流程（`RulesEngine.apply`）

1. **预检**（不改状态）：`phase` 是否接受该 kind；`actorPlayer == activePlayer`（Deploy 两方都可作为行动者）；`expectedRevision == state.revision`。失败返回 `STALE_REVISION` / `NOT_YOUR_TURN` / `WRONG_PHASE`。
2. **投影并校验**：`view = project(state, actor)`；`validate(view, action)`。失败返回公开错误码。**状态与 RNG 未被触碰。**
3. **开事务**：`working = deepcopy(state)`（状态很小，深拷贝成本远低于手写回滚）；`actionId += 1`；新建 `RuleContext`。
4. **付费**：费用由 `costs.compute_cost(view, action)` 从**行动者自己的投影**算出（己方单位、己方强化、己方计数器在投影中是完整的，与真值恒等），校验通过后把结果写进 `ValidationResult.cost`，这里直接按它扣除。这样预览、校验、扣费三处用的是同一次计算，不可能不一致。随后增加行动计数（疲劳、伤害行动数），消耗一次性减免（第六感、小小巨人、能量涌动、孤高王者豁免）。
5. **执行**：`handlers[kind](ctx, action)`。效果进入队列并依次结算；队列上限 256，超限抛 `RuleOverflow` → 丢弃 `working`，返回 `RULE_EXCEPTION`。
6. **收尾**（固定顺序）：击倒清理与奖励 → 击杀/成长类强化钩子 → 视野重算 → 控制重算 → 宣言维持检查 → 全灭检查 → 是否需要 `PendingChoice`。
7. **需要选择**：写入 `state.pendingChoice`，行动者不变，提交事务并返回（`next_phase = PendingChoice`）。
8. **不变量断言** → 提交：`state = working`；`revision += 1`；追加历史；计算哈希。
9. **切换行动者**：另一方未 `ended` 则轮到另一方，否则仍是当前方；双方 `ended` → 执行 `RoundEnd` 事务。

任何一步失败都不会留下半截状态。被拒绝的命令不进入历史。

## 6. 事件模型

```python
@dataclass
class GameEvent:
    seq: int                      # 事务内序号，从 1 起
    kind: str                     # 事件类型，见下表
    actor: int                    # 行动玩家
    origin_action_id: int
    source_unit_id: Optional[int]
    is_reaction: bool             # 反击 / 拦截 / 警戒
    is_chain: bool                # 元素连锁 / 强化触发的派生效果
    data: Dict[str, Any]          # 与类型相关的载荷
```

事件类型（稳定字符串，界面与日志按此分支）：

| 组 | 类型 |
|---|---|
| 流程 | `action_started` `round_started` `round_ended` `phase_changed` `game_finished` `choice_required` |
| 费用 | `ap_spent` `ep_spent` `ap_gained` `ep_restored` |
| 移动 | `moved` `move_stopped` `collision_revealed` `pushed` |
| 情报 | `scouted` `explored` `tile_cleared` `content_revealed` `clue_gained` |
| 拾取 | `item_gained` `fragment_gained` `rift_opened` `trap_identified` `trap_disarmed` `trap_triggered` |
| 单位 | `unit_awakened` `emergency_awaken` `unit_knocked_out` `hp_changed` `shield_gained` `status_applied` `status_expired` |
| 战斗 | `attack_launched` `damage` `damage_blocked` `intercepted` `counter_attacked` `vigilance_triggered` `chain_conducted` |
| 环境 | `weather_changed` `field_created` `field_expired` `fire_cleared` |
| 成长 | `xp_gained` `rp_gained` `evolved` `specialized` `eviolite_equipped` `eviolite_removed` `skill_learned` `skill_forgotten` |
| 卡牌 | `card_drawn` `card_played` `card_discarded` |
| 强化/融合 | `augment_candidates` `augment_chosen` `augment_triggered` `link_established` `link_triggered` |
| 控制与胜利 | `claim_set` `claim_lost` `cp_gained` `declaration_made` `declaration_cancelled` `declaration_completed` |
| 延迟 | `delayed_cast` `delayed_resolved` `delayed_missed` |

**ViewerEvent** 由 `GameEvent` 派生：`kind`、`text`（中文可读句）、`data`（已按观看者过滤）。过滤规则集中在 `projection.py` 的一张表里（事件类型 × 观看者 → 可见字段），见 `04_RULES_ALGORITHMS_A.md` 第 4.6 节。界面与 AI 只接收 ViewerEvent。

## 7. 运行期选择（PendingChoice）

规格书要求：**能预先知道的选择随初始命令提交**（`GameAction.choice_ids`），只有"探索时才发现的东西"才进入 `PendingChoice`。本原型进入 `PendingChoice` 的只有两种：

| kind | 触发 | 候选 |
|---|---|---|
| `rift_augment` | 探索到裂隙且是本方首次 | 普通池 + 高级池中尚未拥有的强化，最多 3 个 |
| `momentum_move` | 战斗惯性：击倒者可免费移动到相邻一格 | 相邻合法空格 + `skip` |

决策者提交 `ActionKind.CHOOSE`（携带 `choice_ids=[...]`），不切换行动者，不计 AP、不计疲劳。已付费的事务不因选择而退款。

进化分支（伊布）、满槽替换技能、孤高王者/最终共鸣的指定单位、融合链接选项，都作为初始命令的 `choice_ids` 一并提交，由校验器检查其合法性。

## 8. 公开错误码

| 组 | 错误码 |
|---|---|
| 流程 | `STALE_REVISION` `NOT_YOUR_TURN` `WRONG_PHASE` `NOT_DECIDER` `MALFORMED_ACTION` `RULE_EXCEPTION` |
| 资源 | `NOT_ENOUGH_AP` `NOT_ENOUGH_EP` `NOT_ENOUGH_XP` `NOT_ENOUGH_FRAGMENTS` `MISSING_RESOURCE` |
| 单位 | `UNIT_NOT_FOUND` `NOT_YOUR_UNIT` `UNIT_NOT_ACTIVE` `UNIT_DORMANT` `UNIT_DEFEATED` `NO_ACTIVE_UNITS` |
| 目标/路径 | `ILLEGAL_TARGET` `TARGET_NOT_ADJACENT` `TARGET_OUT_OF_RANGE` `TARGET_NOT_REVEALED` `TILE_OCCUPIED` `TILE_NOT_CLEARED` `TILE_NOT_PASSABLE` `ILLEGAL_PATH` |
| 限制 | `STATUS_BLOCKS_ACTION` `DAMAGE_ACTION_LIMIT` `ALREADY_USED_THIS_GAME` `ALREADY_USED_THIS_ROUND` `DECLARE_WINDOW_CLOSED` |
| 卡牌 | `HAND_FULL` `DECK_EMPTY` `CARD_NOT_IN_HAND` `NO_VALID_TARGET` |
| 成长 | `CANNOT_EVOLVE` `EVIO_LITE_EQUIPPED` `EVIO_LITE_REMOVED_THIS_ROUND` `ALREADY_SPECIALIZED` `ALREADY_KNOWN_SKILL` `MUST_KEEP_DAMAGE_SKILL` `EXCLUSIVE_SKILL_IRREPLACEABLE` |
| 控制与胜利 | `NOT_ON_RELIC` `RELIC_CONTESTED` `CONTRIBUTION_ALREADY_CLAIMED` `DECLARATION_NOT_MET` `ALREADY_DECLARED` |
| 融合 | `LINK_UNAVAILABLE` `LINK_TOO_FAR` |

错误码只描述玩家凭自己视角能判断的事实，任何一条都不区分"暗格里是什么"。

## 9. 事务后不变量（`invariants.py`，测试与调试模式全程开启）

1. 存活单位 `1 ≤ hp ≤ maxHp`；`0 ≤ ep ≤ maxEp`；`atk/arm ≥ 0`；`mov ≥ 1`。
2. `ap ≥ 0`；`len(hand) ≤ handLimit`；`fragments ≥ 0`。
3. 每个位置至多一个单位；激活单位是所在格 `occupantId`，休眠单位是所在格 `content=DormantUnit`；二者互斥。
4. 击倒单位 `position is None`，不在任何格的 `occupant` 或 `content` 中。
5. 有内容的格 `terrain` 必为可承载内容的暗格地形；资源与单位不共存。
6. `status.remaining ≥ 1`；`0 ≤ shield ≤ 3`；异常只挂在激活存活单位上。
7. 每方至多一个宣言，且要么当前有效，要么不存在。
8. 牌库 + 弃牌 + 手牌 + 地图未拾取道具中的卡实例 ID 全局唯一。
9. `revision` 单调；历史条目数与已接受命令数一致。
10. `activePlayer` 合法且该玩家未 `ended`（PendingChoice 时为决策者）。
11. 投影不含真值中的未知信息：由 `tests/test_isolation.py` 用"交换两个未知格内容"的方法对照检验。
