# PokéNexus 开发计划

> 依据 `RULEBOOK.md` V2.1 与 `DEVELOPMENT_SPEC.md` V2.1，技术设计见 `design/00–07`。本计划规定**做什么、按什么顺序、怎样算完成**。
>
> 阅读顺序：`design/00_OVERVIEW`（事实基线与硬约束）→ `01_ARCHITECTURE` → `02_STATE_MODEL` → `03_DATA_SCHEMA` → `04A/04B/04C`（规则算法）→ `05_RULINGS`（裁定）→ `06_UI_DESIGN` → `07_AI_SAVE_REPLAY` → 本计划。进度见 `PROGRESS.md`。

## 1. 交付物

| 交付物 | 位置 |
|---|---|
| 可运行的 Python + PyQt5 工程 | `nexus/`、`run.py` |
| 全部规则数据（9 个 JSON） | `nexus/core/data/json/` |
| 自动化测试（T01–T40 全覆盖 + 不变量 + 隔离 + 性能） | `tests/` |
| 规则 AI、存档、回放、批量统计工具 | `nexus/ai/`、`nexus/app/`、`tools/` |
| 素材（和起初的构建脚本） | `assets/`、`resource/assets`（素材仓，子模块）；`tools/build_assets.py` 已在 2026-12-07 去掉，改为运行时直接读 |
| 启动指南、变更日志、测试报告（真实状态、失败用例、未实现项） | `README.md`、`CHANGELOG.md`、`TEST_REPORT.md` |
| 可执行文件（环境支持时） | `dist/`（pyinstaller） |

## 2. 里程碑总览

| 里程碑 | 内容 | 通过的验收测试 | 预估代码量 |
|---|---|---|---|
| **M0** 地基 | 骨架、枚举、RNG、数据文件与校验、素材管线、隔离测试 | T39（部分 T01） | ~2.5k 行（含 JSON） |
| **M1** 核心与建局 | 状态模型、序列化/哈希、选秀、部署、地图生成、状态机、费用、移动、视野与情报、探索/唤醒、投影 | T01–T11 | ~3.5k 行 + 测试 ~1.5k |
| **M2** 战斗 | 强袭与遭遇、目标解析、伤害公式、护盾/守住/异常、反击/拦截/警戒、范围与暗格、推动、天气与场地、连锁、延迟技能、战斗事件渲染 | T12–T21、T28、T37、T39 执行部分 | ~3k 行 + 测试 ~1.5k（实际：引擎 16 个模块 1983 行，测试 7 个文件 1485 行） |
| **M3** 系统闭环 | 卡牌、成长（进化/辉石/专精/学习）、18 个强化、融合、控制、四条仪式与全灭、终局评分、紧急唤醒、完整轮始/轮末 | T22–T27、T29–T33、T38、T39 | ~3k 行 + 测试 ~1.5k（实际：新增 18 个模块 2265 行 + 既有代码净增 315 行；测试新增 9 个文件 2351 行、既有文件净增 177 行） |
| **M4** 可玩 | PyQt5 全部界面、热座交接、规则 AI、存档与回放 | T34–T36、T40 | ~5k 行 + 测试 ~0.8k（实际：界面 36 个模块 5837 行，其中不依赖 Qt 的 6 个 1236 行；规则 AI 11 个模块 1430 行；对局控制器 / 存档 / 回放 5 个模块 805 行；引擎新增 `forecast.py`、`spectator.py` 279 行，既有代码净增 71 行；工具 3 个 509 行。测试新增 11 个文件 3630 行、辅助文件 3 个 784 行，既有测试文件净增 156 行） |
| **M5** 收尾 | 性能、打包、文档、更大批量的平衡统计 | 全量回归 | ~0.8k 行（"100 局 AI 冒烟"的工具与回归已在 M4 做完：`tools/ai_batch.py`、T36） |

每个里程碑结束时：全量测试通过、不变量零违反、`docs/PROGRESS.md` 更新。未通过不得进入下一里程碑（规格书 §2 第 4 条）。

## 3. 任务分解

### M0 · 地基

| 任务 | 内容 | 产出 | 完成标准 |
|---|---|---|---|
| 0.1 | 工程骨架 | 目录、`nexus/__init__.py`、`run.py`、`requirements.txt`、`.gitignore`、`tests/__init__.py`、`README.md` 占位 | `python -m unittest discover -s tests` 可运行 |
| 0.2 | 枚举与常量 | `core/enums.py`、`core/constants.py`（格 ID、邻接、方向、曼哈顿距离） | 单测：81 格 ID 往返、邻接次序上左右下 |
| 0.3 | PCG32 | `core/rng.py` | 对照参考实现的已知输出向量；拒绝采样无偏；同 seed 复现 |
| 0.4 | 数据文件 | 9 个 JSON（逐行录入规则书） | `tools/validate_data.py` 通过：ID 唯一、引用存在、进化无环、牌库 40、地图 81 格、每池 ≥3 |
| 0.5 | 数据注册表 | `core/data/defs.py`、`registry.py`、`rulesetHash` | T39：全部定义加载并解析；非法数据抛 `DataError` |
| 0.6 | 素材管线 | `tools/build_assets.py` → `assets/` | 31 张条带图 + 清单 + 图标 + 特效；重复运行结果一致（2026-12-07 起不再生成条带图：运行时直接从素材仓读，见 `PROGRESS.md` 的 0.6） |
| 0.7 | 隔离守卫 | `tests/test_isolation.py` | AST 扫描：`core` 不引用 PyQt5 / random / time；`ai` 不引用引擎真值 |

### M1 · 核心与建局

| 任务 | 内容 | 验收 |
|---|---|---|
| 1.1 | 状态模型 | `model.py` 全部 dataclass；`serialization.py`；`hashing.py` | 往返序列化不变；哈希稳定（打乱字典插入顺序结果相同） |
| 1.2 | 引擎骨架 | `rules_engine.py` 事务流程、revision、行动者切换、`END`；`RuleContext`；事件队列与上限 | T05、T06 |
| 1.3 | 选秀 | `DRAFT_PICK`、投影中的明/暗牌信息 | T02 |
| 1.4 | 部署与布局 | `DEPLOY` 校验、自动布局算法（`04A` §2.3） | T03（1000 seed） |
| 1.5 | 校验器与费用 | `validator.py`（`legal_commands`、`validate`）、`costs.py`、`preview.py` | T04；被拒命令不改状态与 RNG |
| 1.6 | 轮始/轮末基础 | AP 表、EP 恢复、计数重置、抽牌、双方 `ended` 后进入下一轮 | T04、T06 |
| 1.7 | 移动 | 路径校验、逐格执行、隐藏碰撞停止、地形通行矩阵 | T07、T08 |
| 1.8 | 视野与情报 | `visibility.py`、`intel.py`、线索映射、匿名令牌 | T09（成对状态对照） |
| 1.9 | 投影 | `projection.py`：`PlayerView` 全字段；ViewerEvent 过滤表 | T09；投影不含真值未知字段 |
| 1.10 | 探索与唤醒 | `EXPLORE`、`AWAKEN`、`SCOUT`、`MOVE_EXPLORE` 处理函数；首次发现奖励 | T10、T11 |
| 1.11 | 测试夹具 | `tests/helpers.py`：自定义局面构造器、指定 seed 建局、快速执行命令 | 后续所有战斗测试依赖它 |

### M2 · 战斗

| 任务 | 内容 | 验收 |
|---|---|---|
| 2.1 | 强袭与内容结算 | `BASIC_ATTACK`；未清理格内容的真值 → 结果表 | T12、T13 |
| 2.2 | 目标解析 | 7 种形状、投射/贯穿/岩壁阻断、高台加成、命中快照 | 单测每种形状 |
| 2.3 | 效果执行器 | 全部 op；条件判断（拆在 `combat_pipeline.py` 与 `combat_effects.py`） | T39 扩展：每个技能都能执行 |
| 2.4 | 伤害公式 | 属性修正、免疫、护甲、最低 1、固定伤害 | T14、T15、T16、T17 |
| 2.5 | 防御与异常 | 护盾、守住、异常施加/刷新/到期/免控 | T18、T21 |
| 2.6 | 反应 | 反击、拦截、警戒、反应次数 | T19 |
| 2.7 | 范围与暗格 | AOE 目标顺序、友军免伤、多陷阱完整结算 | T20 |
| 2.8 | 推动、场地、天气 | 推动规则、5 种场地、晴雨、元素连锁 | T28 |
| 2.9 | 延迟技能 | 预知未来施放与轮始结算 | T37 |
| 2.10 | 击倒与奖励钩子 | 击倒流程、击杀归属、战斗 XP/RP | 贯穿 T14–T20 的断言 |

### M3 · 系统闭环

| 任务 | 内容 | 验收 |
|---|---|---|
| 3.1 | 卡牌 | 牌库/手牌/弃牌、11 种卡、弃牌转换 | T22 |
| 3.2 | 成长 | XP/RP 来源与去重、进化（含分支）、辉石、专精、学习机 | T23、T24 |
| 3.3 | 强化 | `AUGMENT_CHOICE` 阶段、18 个 handler、裂隙强化、`PendingChoice` | T25、T26 |
| 3.4 | 融合 | `LINK` 与 6 种链接触发 | T27 |
| 3.5 | 控制 | 共鸣、稳定控制重算、CP | T29 |
| 3.6 | 胜利 | 宣言、维持检查钩子、全灭、到期仪式、终局评分 | T30、T31、T32、T33 |
| 3.7 | 紧急唤醒 | `EMERGENCY_WAKE` | T38 |
| 3.8 | 完整轮流程 | 轮始/轮末全步骤（`04A` §3.1、`04C` §6） | 全量回归 + 随机对局不变量测试 |

### M4 · 可玩

| 任务 | 内容 | 验收 |
|---|---|---|
| 4.1 | 界面骨架 | `app.py`、`main_window.py`、主题、素材加载、主菜单 | 离屏启动不报错 |
| 4.2 | 选秀屏与部署屏 | 12 槽卡、顺序条、交接遮罩、部署交互 | 手动 + 离屏冒烟 |
| 4.3 | 对局屏 | 棋盘绘制、单位动画、面板、行动栏、手牌、日志、预览气泡 | 截图核对布局 |
| 4.4 | 选择对话框与动画 | 进化/替换/链接/强化/裂隙对话框；`Animator` | 动画关闭时结果一致 |
| 4.5 | 结算屏 | 路线、VP 拆分、阵容、统计 | — |
| 4.6 | 规则 AI | 候选、评分、各阶段策略、命令上限 | T36（100 局无非法命令、12 轮内终局） |
| 4.7 | 对局控制器 | `MatchController`、`HumanAgent`、`AgentRunner`（QTimer） | 人机与热座都能走完一局 |
| 4.8 | 存档与回放 | 原子写、加载校验、重放校验哈希、全知回放 | T34 |
| 4.9 | 界面测试 | 交接遮罩保密、主流程无人操作走通 | T35、T40 |

### M5 · 收尾

| 任务 | 内容 | 完成标准 |
|---|---|---|
| 5.1 | 100 局 AI 对 AI 冒烟 | 无非法命令、无死循环、无不变量违反；输出 CSV。（M4 已完成：`tools/ai_batch.py` 与 T36，每次全量测试都跑一遍；M5 只需复查并把结果写进报告） |
| 5.2 | 性能 | 行动均值 ≤ 20ms、AI 决策 ≤ 200ms 达标；不达标则优化并记录 |
| 5.3 | 打包 | `pyinstaller` 产出可执行文件；或写明可复现构建步骤 |
| 5.4 | 文档 | `README.md`（启动、操作、规则速查）、`CHANGELOG.md`、`TEST_REPORT.md`（真实测试数、失败、未实现项）、已知问题 |
| 5.5 | 平衡观测 | 批量统计写入报告，明确标注"未验证平衡" |

## 4. 需求追踪矩阵

| 规格来源 | 实现 | 验收 |
|---|---|---|
| 规则书 §1 胜利条件 | `systems/victory.py`、`04C` §5 | T30–T33 |
| §2 战场与开局 | `data/json/map_standard.json`、`systems/board.py`、`engine/setup.py` | T01、T03 |
| §2.1 选秀 | `engine/setup.py`（`DRAFT_PICK`） | T02 |
| §2.2 部署 | `engine/setup.py`（`DEPLOY`、自动布局） | T03 |
| §3 回合与行动经济 | `engine/round_system.py`、`engine/costs.py` | T04–T06、T26 |
| §3.2 移动与视野 | `systems/movement.py`、`systems/visibility.py` | T07–T09 |
| §4 暗格与遭遇 | `systems/intel.py`、`handlers`（探索/强袭） | T10–T13 |
| §5 战斗、§5.1 范围、§5.2 状态 | `systems/targeting.py`、`damage.py`、`reaction.py`、`status.py` | T14–T21 |
| §6 成长与资源 | `systems/growth.py` | T23、T24 |
| §7 卡牌、强化、环境 | `systems/cards.py`、`augments.py`、`environment.py` | T22、T25、T26、T28 |
| §8 宝可梦与技能 | `data/json/species.json`、`skills.json`、`systems/combat_pipeline.py`、`combat_effects.py` | T39 |
| §9 超融合链接 | `systems/fusion.py` | T27 |
| §10 遗迹 | `systems/control.py` | T29 |
| 规格书 §4 类型与状态 | `core/model.py`、`02_STATE_MODEL.md` | 序列化往返测试 |
| §6 RNG 与公平性 | `core/rng.py`、`engine/setup.py` | T01、T05 |
| §7 状态机 | `engine/rules_engine.py`、`round_system.py` | T04–T06 |
| §8 合法行动与费用 | `engine/validator.py`、`costs.py` | T04、T05、T38 |
| §9 情报隔离 | `engine/projection.py` | T09、T35 |
| §10 战斗精确规则 | `04B` 全文 | T12–T21、T28、T37 |
| §11 成长/牌库/强化/融合实现 | `04C` §1–§4 | T22–T27 |
| §12 控制和胜利 | `04C` §5 | T29–T33 |
| §13 UI/UX | `presentation/`、`06_UI_DESIGN.md` | T40 |
| §14 AI | `nexus/ai/`、`07` §1 | T36 |
| §15 存档回放统计 | `nexus/app/`、`07` §2–§4 | T34 |
| §16 测试矩阵 | `tests/` | T01–T40 |
| §17 阶段与 DoD | 本计划第 2、3、7 节 | — |

## 5. 测试矩阵落点

| 测试 ID | 测试文件 | 测试 ID | 测试文件 |
|---|---|---|---|
| T01 固定 seed 复现 | `tests/acceptance/test_m1_setup.py` | T21 状态刷新与免控 | `tests/acceptance/test_m2_area_status.py` |
| T02 蛇形选秀 | 同上 | T22 满手抽卡/探索道具 | `tests/acceptance/test_m3_cards.py` |
| T03 1000 seed 部署 | 同上 | T23 两阶段进化与辉石 | `tests/acceptance/test_m3_growth.py` |
| T04 费用与交替 | `tests/acceptance/test_m1_actions.py` | T24 进化分支与专精 | 同上（`test_m3_growth`） |
| T05 拒绝不改状态 | 同上 | T25 强化轮次与裂隙 | `tests/acceptance/test_m3_augments.py` |
| T06 一方 End | 同上 | T26 共同进退与第六感 | 同上 |
| T07 地形通行 | 同上 | T27 融合距离与次数 | 同上 |
| T08 隐藏敌人碰撞 | 同上 | T28 雨天、潮湿、传导 | `tests/acceptance/test_m2_env.py` |
| T09 情报隔离成对状态 | 同上 + `tests/test_isolation.py` | T29 遗迹占领与争议 | `tests/acceptance/test_m3_control.py` |
| T10 探索己方休眠 | 同上 | T30 王牌宣言 | `tests/acceptance/test_m3_victory.py` |
| T11 探索敌方休眠 | 同上 | T31 团队/霸权/压制 | 同上 |
| T12 强袭雷电球 | `tests/acceptance/test_m2_basic.py` | T32 全灭与同时全灭 | 同上 |
| T13 强袭各类内容 | 同上 | T33 第 12 轮评分 | 同上 |
| T14 电击杰尼龟 | 同上 | T34 存档/回放 | `tests/acceptance/test_m4_app.py`（`TestSave`、`TestReplay`）+ `tests/test_serialization.py` |
| T15 休眠杰尼龟受击 | 同上 | T35 热座交接 | `tests/acceptance/test_ui.py`（屏上核对）+ `tests/acceptance/test_m4_app.py`（控制器） |
| T16 免疫与双属性 | 同上 | T36 AI 完整对局 | `tests/acceptance/test_m4_app.py`（`TestHundredAiGames`）+ `tests/acceptance/test_m4_ai.py` |
| T17 最低 1 与守住 | 同上 | T37 预知未来 | `tests/acceptance/test_m2_env.py` |
| T18 护盾/守住/状态 | `tests/acceptance/test_m2_defense.py` | T38 紧急唤醒 | `tests/acceptance/test_m3_control.py` |
| T19 反击与拦截 | 同上 | T39 数据加载与执行 | `tests/test_data.py`（数据）+ `tests/acceptance/test_m2_skills.py`（执行） |
| T20 范围多目标多陷阱 | `tests/acceptance/test_m2_area_status.py` | T40 UI 主流程 | `tests/acceptance/test_ui.py`（另见 `test_ui_window.py` 的观战 → 回放流程） |

附加测试：不变量没有单独的测试文件——引擎在每个事务提交之前都断言全部不变量（`nexus/core/engine/invariants.py`），
所以任何测试里的任何一步、以及随机对局里的每一步都在检查它们；计划中的 `test_perf.py`（M5）、以及 `test_rng.py`、`test_isolation.py`、`test_serialization.py`；
M2 另有 `test_targeting.py`（六种形状的目标解析）、`test_m2_rules.py`（战斗命令的拒绝条件、伤害行动上限、击倒与奖励）、
`test_m2_visibility.py`（事件可见性 + 随机对局中逐事件的泄露检查，实现见 `tools/random_smoke.py`）；
`test_source_hygiene.py`（源码卫生：未使用的导入与残留，实现见 `tools/lint_source.py`）。
M3 另有 `test_m3_growth_sources.py`（XP / RP 来源与去重、支援与拦截余量、RP 公开下界）、
`test_m3_augment_effects.py`（18 个强化逐个的效果）、`test_m3_visibility.py`（强化选择与待选择的保密、私有状态、
渲染规则覆盖、泄露检查器自测，另含 2 局以仪式结束的随机对局）；`test_serialization.py` 增加了"在选择阶段中间存档"的往返测试。
T39 中"完整卡牌、强化、融合均能执行"的部分落在 `test_m3_cards.py`（每种卡）、`test_m3_augment_effects.py`（每种强化）、
`test_m3_fusion.py`（每种链接）。
M4 另有：
- `tests/acceptance/test_m4_ai.py`（规则 AI：权重文件、选秀 / 部署 / 强化的选择、行动评分的优先级、确定性、"看不见的东西不影响决定"）
- `tests/acceptance/test_m4_app.py`（对局控制器：热座交接、人机、AI 的非法命令与每轮上限、全知视图只在对局结束后；存档与回放各 5 个用例；
  **T36 的 100 局**在这里）与 `tests/acceptance/test_m4_forecast.py`（已知信息下的伤害预览：只读投影）
- `tests/acceptance/test_ui_model.py`（不依赖 Qt 的界面模型：板面模型与投影一一对应、每条棋盘命令都点得到、这些模块不拉起 PyQt5、情报手册的文字）
- `tests/acceptance/test_ui_text.py`（确认气泡与选择框的文字不透露暗格内容、卡牌说明来自规则数据、结算屏的表格与统计、设置读写）
- `tests/acceptance/test_ui_widgets.py`（样式表、强化 / 裂隙选择框、用过的对话框会被销毁、情报手册、滚动区）
- `tests/acceptance/test_ui_battle.py`（对局屏：选单位、选目标、确认气泡、结束轮次、日志、字体走样式表）
- `tests/acceptance/test_ui_screens.py`（选秀屏、部署屏、交接遮罩）与 `tests/acceptance/test_ui_end.py`（结算屏、回放屏、动画）
- `tests/acceptance/test_ui_window.py`（主窗口：存档 / 读档、关窗口、设置与开发菜单、观战、测试场景；三种目标尺寸下每一屏的布局；
  另起进程把字体放大 20% 再查一遍布局）
- `tests/ui_secrecy.py`（每走一步核对屏上没有不属于当前观看者的私有字符串、没有内部名字）、`tests/ui_pathbot.py`（替人类坐两个座位、只靠界面下完一局的脚本）、`tests/ui_helpers.py`

## 6. 工作方式

1. 每个任务按"写实现 → 写对应测试 → 跑全量 → 修到全绿"闭环，不积压失败。
2. `docs/PROGRESS.md` 作为台账：每个任务一行（状态、涉及文件、测试名、遗留问题）。每完成一个任务即更新——它是跨会话的唯一进度来源。
3. 遇到规则歧义：先查 `05_RULINGS.md`；没有就补一条裁定并写明依据，再实现。
4. 平衡数值只改 `ruleset.json` 并记 `CHANGELOG.md`。
5. 里程碑结束跑一次全量测试并记录到 `TEST_REPORT.md` 的对应小节（真实的通过/失败数）。
6. 不把未完成的功能标为完成；被跳过或未运行的测试在报告中明确列出。

## 7. 风险与对策

| 风险 | 对策 |
|---|---|
| 范围大、周期长，跨会话丢失上下文 | 设计文档即持久记忆；台账记录到任务粒度；每个里程碑开头先读本计划对应小节 |
| 情报泄露 | 校验只看投影（结构性保证）+ T09 成对状态对照 + 隔离测试 |
| Python 性能（深拷贝、命令枚举） | 状态精简；按 revision 缓存投影与合法命令；先测量再优化，不动事务原子性 |
| GIF 帧尺寸不一致 | 构建期统一画布拼条带图，运行期零解码逻辑 |
| Python 3.7 语法限制 | 编码约定（`00_OVERVIEW.md` §6）；禁用海象、`cached_property`、PEP 585/604 |
| 规则歧义导致返工 | 裁定表集中管理；有争议的两条已标注，改判成本控制在一处实现 + 一条测试 |
| 界面在无显示环境无法验证 | 全部界面测试走 `QT_QPA_PLATFORM=offscreen`；本机有真实显示，可手动核对截图 |

## 8. 验收清单（Definition of Done）

方括号里是 M4 结束时的真实状态；全部达成要等 M5。

- [x] 一局能从选秀、部署完整打到结算（热座与人机各一遍）——界面测试里经真实点击走完三整局（T40）
- [x] T01–T40 全部存在且通过，断言精确到字段——M4 起 T34–T36、T40 落地
- [x] 每个事务后 11 条不变量成立；100 局 AI 对局无非法命令、无死循环——引擎每个事务提交前断言不变量；T36
- [x] 同 seed 同命令序列哈希完全一致；回放校验通过——T34
- [x] 热座交接不泄露上家手牌、情报、隐藏格——T35
- [ ] 性能目标达标或如实记录未达标项——**尚未系统测量**（M5）；目前只有顺带的观测值，见 `TEST_REPORT.md`
- [ ] `README.md`、`CHANGELOG.md`、`TEST_REPORT.md` 齐全，未实现项与已知问题如实列出——三份文件都有并如实记录；启动与操作说明在 `README.md`，M5 交付前还会补全（打包、性能、平衡）
