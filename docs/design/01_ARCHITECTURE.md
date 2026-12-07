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
│  │  ├─ enums.py  constants.py  rng.py
│  │  ├─ events.py               # GameEvent、ViewerEvent、事件类型常量
│  │  ├─ actions.py              # GameAction、Cost、ValidationResult、ActionResult
│  │  ├─ model.py                # 汇总导出
│  │  ├─ model_units.py          # UnitState、TileState、IntelRecord、UnitIntel
│  │  ├─ model_game.py           # PlayerState、选秀/部署、GameState
│  │  ├─ data/
│  │  │  ├─ defs.py  ruleset.py  # 定义；Ruleset = 原始字典 + 类型化属性
│  │  │  ├─ validate.py  validate_content.py    # 解析与校验
│  │  │  ├─ registry.py          # DataRegistry：读取 8 个 JSON、交叉校验、rulesetHash
│  │  │  └─ json/                # 8 个数据文件 + manifest.json
│  │  ├─ systems/
│  │  │  ├─ board.py             # 地形通行、视线、可达搜索、推动方向
│  │  │  ├─ visibility.py  intel.py
│  │  │  ├─ targeting.py         # 目标解析：六种形状 → 命中快照
│  │  │  ├─ combat.py  combat_pipeline.py  combat_effects.py  combat_delayed.py   # 战斗流水线
│  │  │  ├─ damage.py  status.py  reaction.py  environment.py   # 伤害与击倒、异常、反应、天气与场地
│  │  │  ├─ growth.py  develop.py  cards.py   # XP/RP 发放与去重；进化/辉石/专精/学习机；牌库与卡牌效果
│  │  │  ├─ augments.py  augment_apply.py  augment_hooks.py   # 强化：三选一与裂隙、选中即结算、对局中触发
│  │  │  ├─ fusion.py  control.py  stability.py   # 融合链接；遗迹控制与 CP；"变化之后重算控制、取消失效宣言"
│  │  │  └─ victory.py  endgame.py   # 宣言条件、维持、终局评分；全灭与到期判定的流程
│  │  ├─ engine/
│  │  │  ├─ context.py           # RuleContext、RuleError、RuleOverflow
│  │  │  ├─ setup.py  setup_layout.py
│  │  │  ├─ costs.py  viewutil.py  validator.py  validator_rules.py  validator_combat.py
│  │  │  │  validator_cards.py  validator_growth.py  validator_meta.py     # 卡牌；培养；玩家行动与 CHOOSE
│  │  │  ├─ candidates.py  candidates_combat.py  candidates_systems.py  candidates_choice.py   # 合法命令；M4 起连同费用（legal_options）
│  │  │  ├─ handlers.py  handlers_systems.py  handlers_choice.py  explore.py  wiring.py   # wiring：把子系统挂到引擎钩子上
│  │  │  ├─ projection.py  projection_units.py  projection_setup.py
│  │  │  ├─ render.py  render_basic.py  render_combat.py  render_effects.py  render_systems.py  render_util.py   # GameEvent → 各观看者的 ViewerEvent
│  │  │  ├─ round_system.py  invariants.py
│  │  │  ├─ codec.py             # 按类型注解生成的 encode / clone（比通用递归快 5 倍）
│  │  │  ├─ serialization.py     # 编解码、state_to_dict / state_from_dict、state_hash
│  │  │  ├─ forecast.py          # M4：已知信息下的预览（技能覆盖哪些格、对已知目标的伤害范围）；只读投影
│  │  │  ├─ spectator.py         # M4：全知视图（结算屏、已结束对局的回放）；不是 PlayerView
│  │  │  └─ rules_engine.py      # 门面
│  ├─ app/
│  │  ├─ match_controller.py      # 对局控制器：驱动阶段、叫 AI、决定"现在该给谁看什么"（不依赖 Qt）
│  │  ├─ agents.py                # HumanAgent、AgentRunner（QTimer 逐条要命令）、agent_name
│  │  ├─ save_service.py          # 原子写、加载校验、write_atomic、运行期目录
│  │  ├─ replay_service.py        # 导出、重放并校验哈希、ReplayPlayer
│  │  └─ paths.py                 # 运行期目录（`Dirs`：存档、回放、设置）：独立运行时的默认值是工程根目录；被接住时由宿主给
│  ├─ ai/
│  │  ├─ ai_weights.json          # 规则 AI 的权重（调参文件，不是规则数据，不进 rulesetHash）
│  │  ├─ base.py                  # AgentContext、IGameAgent
│  │  ├─ weights.py               # 权重的读取与校验
│  │  ├─ knowledge.py             # 由投影推出的局面理解：威胁、步数、暗格内容的先验、每个单位的目标
│  │  ├─ nav.py                   # 只看投影的棋盘几何（通行、可达）
│  │  ├─ evaluator.py             # 给一条合法命令打分；按行动种类分发给下面三个
│  │  ├─ score_map.py  score_combat.py  score_support.py    # 移动 / 探索 / 侦察 / 唤醒 / 共鸣；攻击；辅助
│  │  ├─ phases.py                # 选秀、部署、强化 / 裂隙 / 战斗惯性的选择
│  │  └─ rule_agent.py            # RuleAgent
│  └─ presentation/
│     ├─ app.py                   # QApplication、字体回退、全局样式表；run_gui()、ensure_app()
│     ├─ main_window.py           # 主窗口：各屏、交接遮罩、存档 / 回放 / 设置 / 开发菜单的黏合层；两种运行方式（独立 / 被接住）
│     ├─ assets.py                # 素材：宝可梦的图从素材仓读（`find_assets`、`AssetStore`），本工程自己的图从 assets/ 读
│     ├─ theme.py                 # 颜色、字体、样式表
│     ├─ animator.py              # 事件队列 → 动画播放
│     ├─ events.py                # 给控件直接送鼠标 / 键盘事件（测试与截图工具用）
│     ├─ view_model.py            # 不依赖 Qt：PlayerView → 界面模型与文字
│     ├─ targeting.py             # 不依赖 Qt：行动 → 高亮哪些格、点某格是哪条命令
│     ├─ battle_text.py           # 不依赖 Qt：确认气泡、选择框的文字
│     ├─ result_text.py           # 不依赖 Qt：结算屏的文字与表格
│     ├─ handbook_text.py         # 不依赖 Qt：情报手册的文字
│     ├─ settings.py              # 不依赖 Qt：界面设置的读写
│     ├─ board/                   # board_view.py（自绘棋盘）、tile_painter.py、unit_sprite.py
│     ├─ panels/                  # __init__.py（面板基类、滚动区）、hud.py、victory_panel.py、unit_panel.py、
│     │                           # action_bar.py、hand_view.py、handbook_view.py、log_view.py
│     └─ screens/                 # main_menu.py、draft_screen.py、deploy_screen.py、battle_screen.py、handoff_screen.py、
│                                 # result_screen.py、replay_screen.py、dialogs.py、choice_dialogs.py、confirm_bubble.py
├─ tools/
│  ├─ validate_data.py            # 独立的数据校验 CLI
│  ├─ lint_source.py             # 源码卫生检查：未使用的导入、文件尾残留、枚举假值判断
│  ├─ random_smoke.py            # 随机整局冒烟 + 逐事件可见性检查
│  ├─ ai_batch.py                 # 无界面批量对局 → CSV
│  ├─ replay_cli.py               # 命令行回放 / 存档校验
│  └─ ui_snapshot.py              # 界面截图（核对布局用）
├─ resource/assets/               # 素材仓 PBE_assets，子模块：pkm/<species>.gif（棋子）、icon.zip（小图标）；不进本仓库
├─ assets/                        # 本工程自己的图，纳入版本管理（20 张：fx/ 18 张、ui/bg.png、ui/app_icon.png）
├─ tests/                         # 见 DEVELOPMENT_PLAN 第 5 节
├─ saves/  replays/               # 运行期生成（存档、设置、回放；不进版本管理）
```

## 3. 模块职责与关键接口

```python
# nexus/core/engine/rules_engine.py（M4 末的实际接口）
class RulesEngine:
    def __init__(self, registry: DataRegistry, state: GameState)
    @classmethod
    def new_game(cls, registry: DataRegistry, seed: int = 0, options=None) -> "RulesEngine"   # options：对局选项（自动拦截开关）

    def view_for(self, player: int) -> Dict[str, Any]            # 给界面、AI、校验器
    def legal_commands(self, player: int) -> List[GameAction]
    def command_options(self, player: int) -> List[CommandOption] # 合法命令连同费用（界面列按钮、AI 打分用）
    def validate_action(self, action: GameAction) -> ValidationResult
    def preview(self, player: int, action: GameAction) -> Dict[str, Any]   # 是否合法、费用、已知信息
    def apply(self, action: GameAction) -> ActionResult   # 唯一改变状态的入口
    def events_for(self, player: int) -> List[ViewerEvent]  # 最近一次 apply 在某个观看者眼里的样子
    def spectator_view(self) -> Dict[str, Any]              # 全知视图：只在对局结束后提供
    def options(self) -> Dict[str, Any]                     # 对局选项（随存档与回放保存）
    def state_hash(self) -> str
```

存档 / 回放用的 `state_to_dict` / `state_from_dict` / `state_hash` 在 `engine/serialization.py`，不在门面上。`CommandOption` 是一个 dataclass：`action: GameAction` 加 `cost: Cost`——同一条合法命令连同引擎按行动者自己的投影算好的最终费用（AP、EP、是否免费、疲劳附加），界面与 AI 直接用，不自己再算一遍。

| 层 | 类/模块 | 职责 | 不许做 |
|---|---|---|---|
| core.data | `DataRegistry` | 读 9 个 JSON、校验、冻结为只读定义、计算 `rulesetHash` | 含任何运行状态 |
| core.engine | `RulesEngine` | 事务边界、revision、历史、行动者切换、阶段推进 | 被 Qt 调用 |
| core.engine | `validator.py` | `legal_commands(view)` 与 `validate(view, action)` | 读取 `GameState` |
| core.engine | `projection.py` | 由公共状态 + 玩家私有知识构造 `PlayerView` | 输出任何玩家不该知道的字段 |
| core.engine | `forecast.py` | 已知信息下的预览（覆盖格、伤害范围） | 读取 `GameState` |
| core.engine | `spectator.py` | 全知视图（结算、已结束对局的回放） | 被当作 `PlayerView` 发给任何一侧 |
| core.engine | `handlers.py`、`handlers_systems.py`、`handlers_choice.py` | 24 种 `ActionKind` 的执行函数，签名统一 `(ctx, action, validation) -> None`，效果经 `ctx.emit(...)` 入队；导入即注册 | 直接改界面或写日志 |
| core.systems | `*.py` | 纯函数或以 `state` 为首参的小类 | 持有跨事务缓存 |
| app | `MatchController` | 驱动阶段；决定"现在谁是观看者、给谁看什么"；向 AI 要 `AgentContext` 并 `apply`；排播报与交接 | 自行解释规则 |
| app | `IGameAgent` | `decide(context: AgentContext) -> GameAction`；任意阶段（选秀 / 部署 / 对局 / 选择）都走它 | 访问引擎真值 |
| app | `save_service` / `replay_service` | 存档的原子写与加载校验；回放的导出、重放校验、按视角取投影 | 做隐式迁移 |
| ai | `RuleAgent` | 候选 = 引擎给出的全部合法命令；逐条打分；稳定排序 | 使用 `random`、读 `GameState` |
| presentation | `MainWindow` 及各屏 | 把 `PlayerView` 画出来；把点击翻译成合法命令之一；演出 `ViewerEvent` | 做任何规则判断；在交接前保留上一位玩家的数据 |

**上下文对象 `RuleContext`**（每个事务新建一次）承载：`state`、`registry`、`rng`、`events`（效果队列）、`origin`（actionId / sourceUnitId / isReaction / isChain）、`actor`。所有系统函数通过它读写状态并发出事件，保证事件都带来源标记。

### 3.1 对局控制器（`app/match_controller.py`）

控制器是唯一同时接触真值（`RulesEngine`）与投影（`PlayerView`）的运行时层，自己不依赖 Qt。它处在下面六个状态之一：

| 状态 | 含义 | 外界该做什么 |
|---|---|---|
| `IDLE` | 还没有对局 | — |
| `ACTING` | 轮到当前观看者（人类）行动 | 界面经 `submit(action)` 送命令 |
| `PRESENTING` | 正在向当前观看者播报一批事件（动画、日志）；期间不接受命令 | 演完调用 `presentation_done()` |
| `HANDOFF` | 等确认交接："请把设备交给 X"；此时**没有观看者**，`view()` 为 `None` | 界面清屏并显示遮罩；确认后调用 `confirm_handoff()` |
| `AI_TURN` | 轮到 AI | `AgentRunner` 过一小会儿调用 `ai_step()`（每次只提交一条命令） |
| `FINISHED` | 对局结束 | 此时才提供 `spectator_view()` |

每条被接受的命令之后，控制器按观看者排好"要播报的事件"：行动者先；热座（两位都是人）下另一位也要看自己眼里的那一份，除非开了快速交接。排到谁，先确认他面前没有别人的数据（必要时经过 `HANDOFF`），再播报。人机模式只有一位人类，他始终是观看者，不需要交接。AI 对 AI（观战）时观众坐在某一方的位置上，看到的仍是那一方**自己的投影**。

给外界的只读信息只有：`view()`（当前观看者自己的投影，按 revision 缓存）、`options()`（他的合法命令，只在 `ACTING` 下非空）、`events` / `reveal`（待播报的东西）、`spectator_view()`（仅 `FINISHED`）、`debug_view()`（仅开发菜单）。对界面而言，未结束的对局要拿全知视图只有 `debug_view()` 这一条路，且控制器以 `developer=False` 建立时它会抛错。

AI 的保护：AI 给出的命令不在合法集合里、或被引擎拒绝，记入 `illegal_attempts` 并替它结束轮次；每轮命令数达到 `ai.max_commands_per_round`（32）时改交 `END`，记入 `capped_commands`。这两个数都应为 0（T36 断言）。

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

`RoundStart` / `RoundEnd` 是瞬态阶段：触发它们的那个命令提交之后，引擎立刻用独立的事务把它们执行完，再一次返回全部事件。
`AugmentChoice` 里先由玩家 0 选、再由玩家 1 选（与当轮先手无关），各提交一次 `CHOOSE`；`PendingChoice` 只有决策者能提交 `CHOOSE`，提交之后行动权才交给对方。
`Draft` / `Deploy` 阶段的动作也走 `RulesEngine.apply`（`ActionKind.DRAFT_PICK`、`DEPLOY`），进入同一个历史与哈希链，回放才能从零复现整局。`Deploy` 中两方独立提交，**双方都提交后**才用 RNG 生成剩余地图并进入 `round=1`。初始 `round=0`。

## 5. 单个命令的事务流程（`RulesEngine.apply`）

1. **预检**（不改状态）：`phase` 是否接受该 kind；`actorPlayer == activePlayer`（Deploy 两方都可作为行动者）；`expectedRevision == state.revision`。失败返回 `STALE_REVISION` / `NOT_YOUR_TURN` / `WRONG_PHASE`。
2. **投影并校验**：`view = project(state, actor)`；`validate(view, action)`。失败返回公开错误码。**状态与 RNG 未被触碰。**
3. **开事务**：`backup = clone(state)`（状态很小，克隆成本远低于手写回滚），事务直接在 `state` 上进行；`actionId += 1`；新建 `RuleContext`。
4. **付费**：费用由 `costs.compute_cost(view, action)` 从**行动者自己的投影**算出（己方单位、己方强化、己方计数器在投影中是完整的，与真值恒等），校验通过后把结果写进 `ValidationResult.cost`，这里直接按它扣除。这样预览、校验、扣费三处用的是同一次计算，不可能不一致。随后增加行动计数（疲劳、伤害行动数），消耗一次性减免（第六感、小小巨人、能量涌动、孤高王者豁免）。
5. **执行**：`HANDLERS[kind](ctx, action, validation)`。效果进入队列并依次结算；队列上限 `ruleset.eventCap`，超限抛 `RuleOverflow` → 恢复 `backup`，返回 `RULE_EXCEPTION`。执行器自己抛出的 `RuleError(code)` 同样恢复 `backup` 并返回该错误码。
6. **收尾**（固定顺序，`_after`）：战斗惯性的待选择 → 重算控制并取消失效宣言（`stability.settle`）→ 视野重算 → 全灭检查 → 需要 `PendingChoice` 时进入该阶段并把行动者设为决策者。控制与宣言的检查在每次位置 / 生命 / 激活状态变化之后**当场**也做一次，这里只是兜底。
7. **不变量断言** → 提交：`revision += 1`；追加历史与公共日志。
8. **切换行动者**：另一方未 `ended` 则轮到另一方，否则仍是当前方；双方 `ended` → 执行 `RoundEnd` 事务。
9. **最后计算哈希**，写进刚追加的那条历史。行动者的切换也是这次事务的一部分，所以哈希必须在它**之后**算——先算哈希再换行动者的话，两份只差"轮到谁"的状态会有同一个哈希。

一条命令之后引擎可能自动执行若干瞬态阶段（`RoundStart` / `RoundEnd`），各自是一个独立事务（历史里的 `kind` 为 `SYSTEM`），各自有哈希。`ActionResult.state_hash` 与回放文件里的 `hashes[i]` 都是"这条命令连同其后自动事务"之后的最终哈希。

任何一步失败都不会留下半截状态。被拒绝的命令不进入历史。

**待选择**不另开事务：它在第 6 步被写入并随本事务提交（`next_phase = PendingChoice`，行动者即决策者），已付的 AP 不退。决策者的 `CHOOSE` 是下一个事务，结算完才按第 8 步切换行动者。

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

事件类型（稳定字符串，界面与日志按此分支；共 64 种，定义在 `nexus/core/events.py` 的 `Ev`）：

| 组 | 类型 |
|---|---|
| 流程 | `action_started` `round_started` `round_ended` `phase_changed` `game_finished` `choice_required` |
| 费用 | `ap_gained` `ep_restored` |
| 移动 | `moved` `move_stopped` `move_bonus` `collision_revealed` `pushed` |
| 情报 | `scouted` `explored` `tile_cleared` |
| 拾取 | `item_gained` `fragment_gained` `rift_opened` `trap_identified` `trap_disarmed` `trap_triggered` |
| 单位 | `unit_awakened` `emergency_awaken` `unit_knocked_out` `hp_changed` `shield_gained` `status_applied` `status_expired` |
| 战斗 | `attack_launched` `damage` `intercepted` `counter_attacked` `vigilance_triggered` `chain_conducted` |
| 环境 | `weather_changed` `field_created` `field_expired` |
| 成长 | `xp_gained` `rp_gained` `evolved` `specialized` `eviolite_equipped` `eviolite_removed` `skill_learned` `skill_forgotten` |
| 卡牌 | `card_drawn` `card_played` `card_discarded` |
| 强化/融合 | `augment_candidates` `augment_chosen` `augment_triggered` `link_established` `link_triggered` |
| 控制与胜利 | `claim_set` `claim_lost` `claim_failed` `cp_gained` `declaration_made` `declaration_cancelled` `declaration_completed` |
| 延迟 | `delayed_cast` `delayed_resolved` `delayed_missed` |

`phase_changed` 目前只在部署完成、进入第 1 轮时发出一次；轮始 / 轮末由 `round_started` / `round_ended` 表示。

**ViewerEvent** 由 `GameEvent` 派生：`kind`、`text`（中文可读句）、`data`（已按观看者过滤）。每条规则是一个函数 `(state, registry, viewer, event) -> ViewerEvent | None`，按事件类型查表分发，表分布在 `engine/render.py`（流程）与 `render_basic.py`、`render_combat.py`、`render_effects.py`、`render_systems.py`。**没有规则的事件只给出类型名、不带任何字段**：新增事件类型却忘了写可见性规则时，宁可什么都不显示，也不会把原始字段漏出去（`test_m3_visibility` 断言每个类型都有规则）。界面与 AI 只接收 ViewerEvent。

## 7. 运行期选择（PendingChoice）

规格书要求：**能预先知道的选择随初始命令提交**（`GameAction.choice_ids`），只有"探索时才发现的东西"才进入 `PendingChoice`。本原型进入 `PendingChoice` 的只有两种：

| kind | 触发 | 候选 |
|---|---|---|
| `rift_augment` | 探索到裂隙且是本方首次 | 普通池 + 高级池中尚未拥有的强化，最多 3 个 |
| `momentum_move` | 战斗惯性：击倒者可免费移动到相邻一格 | 相邻合法空格 + `skip` |

决策者提交 `ActionKind.CHOOSE`（携带 `route` 与 `choice_ids`），不计 AP、不计疲劳；结算完才切换行动者。已付费的事务不因选择而退款。

`CHOOSE` 同时用于三个地方，靠 `route` 区分：

| `route` | 所处阶段 | `choice_ids` |
|---|---|---|
| `momentum` | `PendingChoice`（战斗惯性） | `["<格 ID>"]` 或 `["skip"]` |
| `rift` | `PendingChoice`（裂隙） | `[强化ID, "unit:<单位ID>"...]` 或 `["skip"]`（放弃） |
| `augment` | `AugmentChoice`（第 2 / 5 / 8 轮） | `[强化ID, "unit:<单位ID>"...]`；三选一必须选一个 |

强化 ID 必须是该玩家自己的候选（候选对对手保密）；需要指定单位的强化（孤高王者 1 个、最终共鸣至多 2 个）把单位跟在后面，存活单位不足时按实际数量给。投影里的 `pending`（裂隙与战斗惯性的候选）和 `augment.candidates`（三选一的候选）只有本人能看到。

进化分支（伊布）、满槽替换技能（`choice_ids` 里的 `replace:<旧技能ID>`）、融合链接选项，作为初始命令的 `route` / `choice_ids` 一并提交，由校验器检查其合法性。

## 8. 公开错误码

| 组 | 错误码 |
|---|---|
| 流程 | `STALE_REVISION` `NOT_YOUR_TURN` `WRONG_PHASE` `WRONG_ROUND` `MALFORMED_ACTION` `RULE_EXCEPTION` `SETUP_FAILED` |
| 资源 | `NOT_ENOUGH_AP` `NOT_ENOUGH_EP` `NOT_ENOUGH_XP` `NOT_ENOUGH_FRAGMENTS` `CARD_NOT_IN_HAND` `HAND_FULL` `DECK_EMPTY` |
| 单位 | `UNIT_NOT_FOUND` `UNIT_DORMANT` `UNIT_DEFEATED` `STATUS_BLOCKS_ACTION` `ALREADY_REVEALED` |
| 目标/路径 | `ILLEGAL_TARGET` `TARGET_NOT_ADJACENT` `TARGET_OUT_OF_RANGE` `TILE_OCCUPIED` `TILE_NOT_DARK` `ILLEGAL_POSITION` `ILLEGAL_PATH` |
| 限制 | `DAMAGE_ACTION_LIMIT` `ALREADY_USED` `ALREADY_USED_THIS_ROUND` `ALREADY_TAKEN` `ALREADY_SUBMITTED` |
| 卡牌 | `NO_VALID_TARGET` `USE_EVOLVE`（进化石要走 `EVOLVE`）`USE_LEARN`（学习机要走 `LEARN`） |
| 成长 | `EVIOLITE_EQUIPPED` `EVIOLITE_JUST_REMOVED` `NOT_EQUIPPED` `ALREADY_SPECIALIZED` `ALREADY_KNOWN` `SKILL_SLOTS_FULL` `SKILL_NOT_KNOWN` `EXCLUSIVE_SKILL` `NO_DAMAGE_SKILL` |
| 选择 | `WRONG_CHOICE` `ILLEGAL_CHOICE` |
| 控制与胜利 | `RELIC_CONTESTED` `DECLARE_NOT_READY` `ALREADY_DECLARED` |
| 融合 | `LINK_REQUIREMENTS`（距离过远用 `TARGET_OUT_OF_RANGE`，已建立过用 `ALREADY_USED`） |

与设计初稿相比改名或合并的有：不是自己的单位、单位未激活、不在遗迹上一律用 `ILLEGAL_TARGET`；"现在轮到别人"用 `NOT_YOUR_TURN`；"已在己方稳定控制之下、贡献也领过"用 `NO_VALID_TARGET`；`DECLARE_NOT_MET` 现为 `DECLARE_NOT_READY`。`NOT_IMPLEMENTED` 保留为兜底，目前没有任何行动会返回它。

错误码只描述玩家凭自己视角能判断的事实，任何一条都不区分"暗格里是什么"。例如相邻只有隐藏敌人时的遗迹共鸣会被接受（结算时才失败），而不是 `RELIC_CONTESTED`（R-11）。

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
10. `activePlayer` 合法（`PendingChoice` 时为决策者）。
11. 投影不含真值中的未知信息：由 `tests/test_isolation.py` 用"交换两个未知格内容"的方法对照检验。

M3 追加、同样每个事务后断言的：

12. **成长账目**：XP、RP 不为负；支援 / 拦截余量在 0–2；额外 AP 不超过上限；链接成员必须都活着；技能列表与专属标记等长。
13. **控制与宣言**：留下来的 `claim_owner` 必须此刻稳定；留下来的宣言必须此刻仍成立（对局结束后不再检查）。
14. **阶段一致**：`pending_choice` 只存在于 `PENDING_CHOICE`，强化候选只存在于 `AUGMENT_CHOICE`。

技能槽上限不在这里断言（测试夹具会为了逐一检验技能而给单位塞进任意多的技能），由校验器与 `test_m3_growth` 负责。
