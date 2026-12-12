# 开发台账

> 跨会话的唯一进度来源。每完成一个任务就更新这里：状态、涉及文件、对应测试、遗留问题。状态取值：`[ ]` 未开始 · `[~]` 进行中 · `[x]` 完成 · `[!]` 受阻（写明原因）。
> 任务定义见 `DEVELOPMENT_PLAN.md` 第 3 节；规则细节见 `design/`。

## 当前状态

- 阶段：**M0–M4 完成**，M5 未开始。标准原型的规则引擎（`nexus/core`）已全部实现，一局可以从选秀完整走到结算；界面、热座交接、规则 AI、
  存档与回放（`nexus/presentation`、`nexus/ai`、`nexus/app`）也已实现——在工程根目录下 `python run.py` 就能玩（热座 / 人机 / 观战）。版本 `0.4.0`
- 全量测试：`python -X utf8 -m unittest discover -s tests -t .`（在工程根目录运行；`-X utf8` 避免中文在 GBK 控制台乱码；单跑一个文件用 `-p "test_m3_cards.py"`
  或 `-m unittest tests.acceptance.test_ui`；解释器用 `D:\Anaconda3\envs\py37\python.exe`）。M4 结束时 477 个用例、38 个模块；
  2026-12-07 起 **506 个用例、39 个模块**（多了素材和"被别的程序接住"的用例，`TEST_REPORT.md` 第 7 节），约 3–5 分钟
  （其中 100 局 AI 对局的 T36 与三整局界面走子的 T40 各占不到一分钟；界面测试走 Qt 的离屏平台）。同一套在
  Python 3.12（3.12.3、PyQt5 5.15.11）上也跑过
- **素材仓是子模块**：`git submodule update --init resource/assets`。2026-12-07 起宝可梦的图不再抽成条带图放进仓库，
  运行时直接从素材仓读（任务 0.6 的备注、`design/06_UI_DESIGN.md` 第 7 节）。**同一天晚上，旧的条带图、小图标和清单
  从全部历史里拿掉了，提交号都换过**（对照表在 `CHANGELOG.md`；重写之前克隆的仓库要重新对齐）
- **两种运行方式**（2026-12-07）：自己作为一个仓库运行（`python run.py`），或者被别的程序接住——现在是
  Pokemon_Battle_Env 的大厅，它把本仓库挂在 `games/pokenexus`。被接住时用 `MainWindow(…, embedded=True, data_root=…,
  assets=…)`，见 `README.md`"两种运行方式"、`nexus/presentation/main_window.py` 的模块说明和 `tests/test_host.py`
- 跑单个测试模块不要加 `-I`（隔离模式会把当前目录移出 import 路径）
- 改了界面之后：`python tools/ui_snapshot.py --out snapshots [--size 1280x720]` 出 12 张截图，**在本机真实平台上也跑一遍**（测试用的是离屏平台 100 DPI，
  本机是 125%——只在后者出现的布局问题已经碰到过一次）；`snapshots/` 不进版本管理，看完把里面的 `scratch/` 删掉
- 随机对局冒烟（改引擎后要重跑）：`python tools/random_smoke.py 200 1000 uniform` → 200 局完整对局，零崩溃、零不变量违反、零事件泄露。**纯随机对局总是走到第 12 轮**（宣言 / 全灭路径走不到），所以另有 `python tools/random_smoke.py 140 3100 greedy`（"进取"策略，会去占遗迹、宣言）→ 140 局、其中 7 局以仪式结束、零问题。全灭在随机对局里从未出现。回归里保留 3 局纯随机 + 2 局进取（`test_m2_visibility`、`test_m3_visibility`）
- 规则 AI 对 AI：`python tools/ai_batch.py --games 100 --seed 1 --out <csv> --workers 4`（T36 每次全量测试都跑：零非法命令、零触发上限、全部 12 轮内终局）
- 真实的测试状态另见根目录 `TEST_REPORT.md`（每次里程碑结束更新，含"没有被验证的东西"）
- 随机对局覆盖不到、只由定向测试保证的事件：预知未来（`delayed_*`）、元素连锁、警戒触发、隐藏敌人相邻时的共鸣失败、技能替换、移动撞上隐藏敌人
- 源码卫生检查：`python tools/lint_source.py`（未使用的导入、文件尾残留、`if False` / `__import__` / TODO、`nexus/` 里文件中间的导入、`ElementType.NORMAL` 假值判断等）；`tests/test_source_hygiene.py` 同时断言仓库干净、且检查器对每类残留都抓得到
- 下一步：M5 · 任务 5.2 性能（5.1 的 100 局冒烟已在 M4 做完）
- 用户已确认（2026-11-28）：`git init` 开启；R-01、R-02 按默认裁定
- **待用户过目的裁定**（开发按默认推进）：R-25（水系直线技能的潮湿落在射线覆盖的每一格）；M3 新增 R-35–R-54，其中影响玩法、建议过目的四条是 **R-40**（卡牌指定的单位必须能主动行动：休眠伙伴、睡眠中都不行）、**R-46**（能量储备也给此后才唤醒的休眠单位——规则书字面只说"激活单位"，这里按设计文档）、**R-39**（战斗惯性的免费移动只在行动阶段的击倒后给出）、**R-51**（护盾、警戒、移动加成、暴露的清理放在下一轮轮始）。见 `design/05_RULINGS.md`
- **待用户过目的界面取舍**：热座默认是"每走一步设备都要交给对手看一遍播报，再交回来"；设置里的"快速交接"改成只在换人时交接，代价是轮到他时看不到对手刚才行动的播报。默认取哪一种见下面的决定记录
- **未验证**：平衡性（数值照规则书录入，没有做过平衡验证）；真实显示器上的人工试玩；性能指标；打包（都是 M5）

## M0 · 地基 —— 已完成

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 0.1 工程骨架 | [x] | `run.py`、`nexus/__init__.py`、`requirements.txt`、`.gitignore` | `run.py --selftest` | 界面入口留到 M4，当前 `run.py` 不带参数会因缺 `presentation.app` 报错，属预期 |
| 0.2 枚举与常量 | [x] | `core/enums.py`、`core/constants.py` | `tests/core/test_constants.py`（14） | `ActionKind` 实为 **24** 种（规格 21 + DRAFT_PICK + DEPLOY + EMERGENCY_WAKE），文档已同步 |
| 0.3 PCG32 | [x] | `core/rng.py` | `tests/core/test_rng.py`（15） | 参考向量与官方演示一致 |
| 0.4 数据文件 | [x] | `core/data/json/` 8 个 JSON + `manifest.json` | `tools/validate_data.py` | 校验器抓到 3 处录入错误并已修正：漏录能量球/高速移动；翅膀攻击错给火恐龙 |
| 0.5 数据注册表 | [x] | `core/data/defs.py`、`ruleset.py`、`validate.py`、`validate_content.py`、`registry.py` | `tests/test_data.py`（T39 数据部分，34） | `Ruleset` 是"原始字典 + 类型化属性"包装类 |
| 0.6 素材管线 | [x] | `tools/build_assets.py` → `assets/`（2.6MB，31 条带图 1541 帧 + 31 图标 + 18 特效） | `tests/test_assets.py`（8，含重复构建逐字节一致） | **2026-12-07 改掉**：不再生成条带图，运行时直接从素材仓（子模块 `resource/assets`）读；`build_assets.py`、`assets/sprites/`、`assets/icons/`、`assets/manifest.json` 删除，`tests/test_assets.py` 改写为 18 个用例。原因是旧条带图带着 Pillow 9.5 解码留下的残影，而 3.12 上装不回 Pillow 9.5（`design/06_UI_DESIGN.md` 第 7 节、`CHANGELOG.md`） |
| 0.7 隔离守卫 | [x] | `tests/test_isolation.py`（7） | — | AI、界面目录为空时相应用例自动跳过 |

## M1 · 核心与建局 —— 已完成（2026-11-28）

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 1.1 状态模型 | [x] | `core/model_units.py`、`model_game.py`、`model.py`（汇总导出）、`core/events.py`、`core/actions.py`、`engine/codec.py`、`engine/serialization.py` | `tests/test_serialization.py`（12） | 编解码按类型注解为每个状态类生成专用函数：编码 7.1→1.1ms、克隆 6.0→1.9ms |
| 1.2 引擎骨架 | [x] | `engine/rules_engine.py`、`engine/context.py`、`engine/invariants.py`、`engine/render.py` | T05、T06 | `engine.events_for(player)` 给任意观看者取过滤后的事件 |
| 1.3 选秀 | [x] | `engine/setup.py` | T02 | 初始伙伴在选秀结束时抽取（对局开始后才向拥有者展示） |
| 1.4 部署与布局 | [x] | `engine/setup.py`、`engine/setup_layout.py` | T03（1000 seed，约 3 秒） | |
| 1.5 校验器与费用 | [x] | `engine/validator.py`（分发）、`validator_rules.py`（各阶段规则）、`viewutil.py`（视图查询）、`candidates.py`（合法命令枚举）、`costs.py` | T04、T05、T09 | 校验只读投影；未实现的行动种类返回 `NOT_IMPLEMENTED`，不出现在合法命令里 |
| 1.6 轮始/轮末基础 | [x] | `engine/round_system.py` | T04、T06 | 轮始免费抽牌、AP 表、EP 恢复、计数重置；**轮末只有框架**（状态结算、控制、胜负靠 M2/M3 注册的钩子） |
| 1.7 移动 | [x] | `systems/board.py`、`engine/handlers.py` | T07、T08 | 飞行/穿墙可越过岩壁：路径校验区分"可经过"与"可停留" |
| 1.8 视野与情报 | [x] | `systems/visibility.py`、`systems/intel.py` | T08、T09 | 线索是侦察那一刻的快照，不随真值变化 |
| 1.9 投影 | [x] | `engine/projection.py`、`projection_units.py`、`projection_setup.py`、`engine/render.py` | T02、T09 | |
| 1.10 探索与唤醒 | [x] | `engine/explore.py`、`engine/handlers.py`、`systems/growth.py`（M1 时只有发现奖励）、`systems/cards.py`（M1 时只有抽牌） | T10、T11 | M1 时探索裂隙返回 `NOT_IMPLEMENTED`（如实拒绝而不是假装成功）；**M3 已实现**，见 3.3 |
| 1.11 测试夹具 | [x] | `tests/helpers.py`（`Harness`：`arena()` 干净场地、`set_active` / `set_dormant` / `set_content` / `set_item`） | — | 夹具直接改真值，只给测试用 |

M1 期间由测试抓到并修掉的真实缺陷（都记在这里，免得以后重犯）：

- 编码器把 `IntEnum` 当成整数写出（应写成员名）
- 状态哈希先整体编码再丢弃 `history`，对局越长越慢（16ms → 7.7ms）
- 单位走进"自己确知为空"的暗格后，该格没有公开清理（不变量断言拦下）
- 飞行/穿墙单位无法越过岩壁（路径校验与可达搜索要求每一格都可停留）
- 轮始漏了免费抽牌
- 碰撞时给玩家自己的单位建了"敌方档案"并分配了令牌
- 轮始把布尔字段重置成整数 `0`，存档往返后 JSON 文本变化、哈希对不上

## M2 · 战斗 —— 已完成（2026-11-28）

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 2.1 强袭与内容结算 | [x] | `systems/combat.py`（`basic_attack`）、`systems/combat_effects.py`（格内容） | T12、T13（`test_m2_basic`） | 己方休眠 / 空 / 资源 / 裂隙：无伤 / 清理 / 破坏 / 保留 |
| 2.2 目标解析 | [x] | `systems/targeting.py`、`engine/validator_combat.py` | `test_targeting`（12） | 六种形状；快照分"覆盖到的格"与"命中"两层（R-25） |
| 2.3 效果执行器 | [x] | `systems/combat_pipeline.py`、`combat_effects.py`、`systems/status.py` | T39 扩展（`test_m2_skills`）：42 个技能逐个执行并核对数值；规则书技能表 42 行逐行比对（`test_data`） | 数据效果缺 `on` 曾使跃起/高速移动完全不生效 |
| 2.4 伤害公式 | [x] | `systems/damage.py` | T14–T17（`test_m2_basic`） | 属性修正、免疫、护甲、最低 1、守住为 0、固定伤害 |
| 2.5 防御与异常 | [x] | `systems/status.py`、`systems/damage.py` | T18、T21（`test_m2_defense`、`test_m2_area_status`） | 同名刷新不叠加；冰冻/睡眠免控窗口 |
| 2.6 反应 | [x] | `systems/reaction.py` | T19（`test_m2_defense`） | 反击、拦截、警戒共用每轮一次的反应次数；不递归 |
| 2.7 范围与暗格 | [x] | `systems/combat.py`、`combat_pipeline.py` | T20（`test_m2_area_status`） | 格 ID 升序；友军免伤；施法者被炸倒后余下命中仍结算 |
| 2.8 推动、场地、天气 | [x] | `systems/environment.py`、`combat_effects.py` | T28 + 五种场地（`test_m2_env`） | M2 时天气只能由测试直接设置；求雨 / 大晴天两张卡牌在 M3 接入，见 3.1 |
| 2.9 延迟技能 | [x] | `systems/combat_delayed.py`、`engine/wiring.py` | T37（`test_m2_env`） | 轮始钩子结算；施法者死亡不取消 |
| 2.10 击倒与奖励钩子 | [x] | `systems/damage.py`（`knock_out` 与四个钩子列表） | `test_m2_rules`、T19/T20 | 环境击倒计对方玩家击杀数、无单位奖励 |
| 2.11 校验与合法命令 | [x] | `engine/validator_combat.py`、`candidates_combat.py`、`costs.py` | `test_m2_rules` | 每轮至多 2 次伤害行动；无实际效果的命令拒绝 `NO_VALID_TARGET` |
| 2.12 事件渲染 | [x] | `engine/render_combat.py`、`render_effects.py`、`render_util.py` | `test_m2_visibility`（含 3 局随机对局的逐事件泄露检查） | 按设计 04A §6 分发；渲染不改动状态 |
| 2.13 装配 | [x] | `engine/wiring.py`（`MOVE_HOOKS`、轮始/轮末钩子） | — | M3 在这里追加控制、CP、胜负钩子 |
| 2.14 开发守卫 | [x] | `tools/lint_source.py`、`tools/random_smoke.py`、`tests/test_source_hygiene.py`（8） | — | 把本里程碑反复出现的低级错误变成会失败的测试 |

M2 期间由测试抓到并修掉的真实缺陷（战斗模块在接入引擎之前从未执行过，前五条是第一次跑就暴露的）：

- 技能费用去 `ruleset.costs` 查表，而技能的 AP 写在技能数据里（`KeyError: 'skill'`）
- 数据里 `damage` / `push` 效果没有 `on` 字段，结算流水线直接跳过——**任何伤害都不会发生**（加载时补默认值 `hit`）
- `TypeChart.is_immune` 不存在；`set_weather` 把格对象当成了下标；两处伤害统计引用了未定义的局部变量
- `MOVE_EXPLORE` 的路径本身踏过目标格，随后的探索因格内已无内容抛 `RULE_EXCEPTION`（M1 遗留）
- 移动途中被警戒击倒：`moved` 事件的终点为空，渲染崩溃
- 睡眠中的单位被击后"边醒边反击"（裁定 R-23）
- 范围技能连炸两颗雷电球时，对已倒下的施法者继续扣血，HP 为负被不变量拦下
- 环境击倒（雷电球等）没有计入对方玩家的击杀数
- 跃起、高速移动的移动加成从不生效（数据缺 `on`）；已加载数据校验，任何效果漏写 `on` 都报错
- **一般属性在投影与事件里被写成 `null`**：`ElementType.NORMAL` 的枚举值是 0，三处显示逻辑误用真值判断（M1 起就有，伤害结算不受影响）
- 烟幕、隐匿的烟雾只到本轮末，规则书是 2 轮末（规则集数据键 `field.smoke` 用错了范围，改名 `field.smoke_bomb`）
- 被击倒的单位在对方档案里仍保持"可见"与最后已知位置
- 强袭拆掉陷阱后，对方收不到"该格已清理"的事件（视野里状态是对的，日志里没有）

过程中值得记下的两个教训（都是"工具自己出错"）：

- **一次性的机械清理脚本差点引入新缺陷**：删掉一行 `import` 后其余行号前移，脚本却按旧行号继续改，把两个测试文件的别的导入行覆盖掉了。全量测试当场抓到；事后加做了"对比 HEAD 审计被移除的每个名字"。教训：改行号的脚本必须从后往前处理，或每改一处就重新解析
- **一个从不报警的检查没有意义**：泄露检查器、卫生检查器都补了"必须抓得到"的自测（让渲染不过滤 / 喂给它已知的残留）

## M3 · 系统闭环 —— 已完成（2026-11-29）

引擎侧新增 9 个系统模块（1084 行）与 9 个引擎模块（1181 行），既有代码净增约 315 行；新增 9 个测试文件（2351 行），既有测试净增约 177 行。
24 种 `ActionKind` 全部有执行器，**已没有任何行动返回 `NOT_IMPLEMENTED`**。

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 3.1 卡牌 | [x] | `systems/cards.py`、`engine/validator_cards.py`、`engine/handlers_systems.py`（`PLAY_CARD` / `DISCARD_FOR_ENERGY`）、`engine/costs.py` | T22（`test_m3_cards`，9） | 11 种卡逐张执行并核对数值；满手不丢牌、地图道具原地保留；天气卡对所有人公开卡名，其余只有目标单位对对方可见时才显示"使用了道具" |
| 3.2 成长 | [x] | `systems/growth.py`、`systems/develop.py`、`engine/validator_growth.py` | T23、T24（`test_m3_growth` 7、`test_m3_growth_sources` 9） | XP / RP 八种来源与去重键；支援 / 拦截余量；进化（含伊布三分支）、辉石、专精、学习机；RP 公开下界 |
| 3.3 强化 | [x] | `systems/augments.py`、`augment_apply.py`、`augment_hooks.py`、`engine/candidates_choice.py`、`engine/handlers_choice.py` | T25、T26（`test_m3_augments` 13、`test_m3_augment_effects` 22） | 18 个强化逐个验证；新增 `AUGMENT_CHOICE` / `PENDING_CHOICE` 两个阶段与 `CHOOSE` 行动；裂隙三选一 |
| 3.4 融合 | [x] | `systems/fusion.py` | T27（`test_m3_fusion`，14） | `LINK` 与 6 种链接各自的触发、距离与每轮一次 |
| 3.5 控制 | [x] | `systems/control.py`、`systems/stability.py` | T29（`test_m3_control`，8） | 共鸣、争议、离开即失去、轮末 CP；隐藏敌人相邻时"接受后失败、不退 AP"（R-11），且蓝方的视图与合法命令与"旁边没人"时完全相同 |
| 3.6 胜利 | [x] | `systems/victory.py`、`systems/endgame.py` | T30–T33（`test_m3_victory`，16） | 四条路线的宣言 / 维持 / 取消 / 到期完成、全灭与同时全灭、第 12 轮评分与两级平分；M1 的临时收尾 `MAX_ROUNDS_UNSCORED` 已移除 |
| 3.7 紧急唤醒 | [x] | `engine/handlers_systems.py`、`engine/validator_meta.py` | T38（`test_m3_control`，3） | 零激活且有休眠伙伴才合法；每方每局一次；位置与身份公开 |
| 3.8 完整轮流程 | [x] | `engine/round_system.py`、`rules_engine.py`、`wiring.py`、`invariants.py`、`projection.py`、`render_basic.py`、`render_systems.py` | 全量回归 + 随机对局 + `test_m3_visibility`（11） | 11 组钩子装配（见 `wiring.py`）；不变量新增成长、控制、待选择三组；64 种事件都有渲染规则，没有规则的事件只给类型名 |

信息隔离的验证方式（`test_m3_visibility`、`test_serialization`）：

- **成对状态对照**：只改动"对手的私有状态"或"自己看不见的东西"（对手的候选与选择、手牌内容与次序、碎片、XP / RP、强化种类与是否已触发、隐藏的相邻敌人），观看者的投影与合法命令必须逐字节不变
- **存档往返**：在"强化三选一"两次选择之间、"裂隙待选择"、"战斗惯性待选择"三种中间状态存档，读档后的新引擎与原引擎各自走完，每一步哈希与最终状态完全相同
- **检查器自测**：让渲染不过滤，泄露检查器必须把 `card_played` / `evolved` / `rp_gained` / `hp_changed` / `xp_gained` 报出来

M3 期间由测试、随机对局和自查抓到并修掉的真实缺陷：

- **刚开局就分出胜负**：`annihilated()` 对"还没有单位"的玩家返回全真（`all([])`），选秀第一次选人就把对局判成平局。全量回归（T01）当场抓到
- **进化辉石白扣一张牌**：`PLAY_CARD` 把牌送进弃牌堆，却从未调用装备逻辑
- **对方看不到我方可见单位的进化**：渲染函数对非拥有者直接返回空
- **探索事件泄露裂隙**：发给其他玩家的 `explored` 事件带着 `content` 字段，等于告诉对方"那格是裂隙"。现在别人只知道"哪一格被清理了"
- **共鸣事件让渲染崩溃**：`claim_set` / `claim_lost` 没带渲染要用的 `player` 字段
- **随机对局里 `NameError`**：`candidates_systems._evolves()` 少一个参数，只有凑齐特定阵容才会走到
- **用卡日志自相矛盾**：先出一行"弃牌转换"、再出一行"使用了卡牌"
- **睡眠中的单位可以被指定用牌**，与"睡眠不能主动行动"及 M2 的既有测试冲突 → 裁定 R-40
- **测试夹具丢事件**：夹具替玩家自动走完选择阶段时，把测试真正想检查的那一步事件覆盖掉了 → 夹具改为先把事件留底

下面两处是测试全绿之后、提交前拿着规则书原文逐条对照实现才发现的（都没有现成的测试覆盖到）：

- **己方单位站在遗迹旁边也算"争议"**：共鸣被拒（`RELIC_CONTESTED`）、已有的控制被立刻清除。规则书 §10 写的是"四邻无激活**敌人**"——只有敌人相邻才构成争议
- **走进自己确知为空的暗格不计入空无之中**：规则书 §7.1 是"每累计清理 2 个不同空格"，而这样清理的空格被漏掉了（只统计了探索和打空）

两处都已修正并各补了一条回归测试。

值得记下的教训：

- **我自己写下的第一稿经常带毛病**：占位的断言、没定义的名字、参数对不上、文件中间的重复导入。它们全部是在"写完一个文件立刻编译 + 卫生检查 + 跑它的测试"时被抓到的，没有一个活到提交。这条纪律不能省
- **测试写错比引擎写错更常见**：新增的 112 个用例首次运行失败时，绝大多数是预期值算错了（手牌张数、行动权交替、属性克制、反应每轮一次、D4 / F4 是水格、遗迹占领会抬高 RP 下界……）。只有一条判断标准：回到规则书原文。不要为了让测试变绿去改引擎
- **"零问题"要连同"覆盖到了什么"一起读**：纯随机对局 200 局零问题，但它们全部走到第 12 轮评分，宣言路径一次都没执行。给冒烟工具加了"进取"策略并在汇总行打印结束方式之后，才发现并补上了这块回归
- **检查器必须证明自己会报警**：新增的每类事件都配了"不过滤时检查器必须报出来"的自测
- **测试全绿不等于符合规则书**：测试证明的是"实现符合写测试的人的理解"。全绿之后再拿规则书原文逐条对照一遍实现，这次就抓到两处测试没想到的偏差（见上）。以后每个里程碑收尾都留这一步

## M4 · 可玩 —— 已完成（2026-11-29）

新增：界面 36 个模块 5837 行（其中不依赖 Qt 的 6 个 1236 行）、规则 AI 11 个模块 1430 行、对局控制器 / 存档 / 回放
5 个模块 805 行、引擎的 `forecast.py` 与 `spectator.py` 279 行、工具 3 个 509 行；既有引擎代码净增 71 行。
测试新增 11 个文件（3630 行）与 3 个辅助文件（784 行）。版本号 `0.4.0`。

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 4.1 界面骨架 | [x] | `presentation/app.py`、`main_window.py`、`theme.py`、`assets.py`、`events.py`、`settings.py`、`screens/main_menu.py`、`dialogs.py` | `test_ui_window.py`、`test_ui_widgets.py::TestTheme` | 一个 `QStackedWidget` 承载各屏，交接遮罩盖在整窗上；字号与粗细走样式表；主窗口不接触真值（只有结算后的全知视图与开发菜单的全图调试两处例外） |
| 4.2 选秀屏与部署屏 | [x] | `screens/draft_screen.py`、`deploy_screen.py`、`handoff_screen.py` | `test_ui_screens.py`（9）、`test_ui_window.py`、T40 | 暗牌选中后先交接再只向拥有者揭示；槽卡高度跟着文字走；交接前每一屏都 `clear()`，用过的对话框立刻销毁 |
| 4.3 对局屏 | [x] | `board/board_view.py`、`tile_painter.py`、`unit_sprite.py`；`panels/hud.py`、`victory_panel.py`、`unit_panel.py`、`action_bar.py`、`hand_view.py`、`handbook_view.py`、`log_view.py`；`screens/battle_screen.py`、`confirm_bubble.py`；不依赖 Qt 的 `view_model.py`、`targeting.py`、`battle_text.py`、`handbook_text.py` | `test_ui_battle.py`（16）、`test_ui_model.py`（11）、`test_ui_text.py`（20）、`test_ui_widgets.py`（15） | 合法目标、费用、预览全部取自引擎给出的合法命令与投影；规格书 §13 点名的东西都在：情报手册、图例、剩余 AP、卡牌说明、己方强化回看。布局在本机真实平台（125% 缩放）上截图核对过：1600×900、1280×720、1180×700 |
| 4.4 选择对话框与动画 | [x] | `screens/choice_dialogs.py`、`dialogs.py`（`PickDialog`）、`animator.py` | `test_ui_widgets.py::TestAugmentDialog` 等、`test_ui_end.py::TestAnimator`（5） | 必须选的三选一 Esc 与关窗都不起作用；动画只是把已经发生的结果演一遍，开或关、看完或跳过，板面都一样。**设计 06 §6 初稿里的动画只做了一部分**，差别如实记在该文档里 |
| 4.5 结算屏 | [x] | `screens/result_screen.py`、`result_text.py` | `test_ui_end.py::TestResultScreen`、`test_ui_text.py::TestResultText` | 路线、终局分拆分、21 项统计（规格书 §15 的每一项都有落点）、双方阵容与"强化选择 / AP 消耗"明细、全知的最终局面；列宽按当前字体量 |
| 4.6 规则 AI | [x] | `ai/base.py`、`weights.py`、`ai_weights.json`、`knowledge.py`、`nav.py`、`evaluator.py`、`score_map.py`、`score_combat.py`、`score_support.py`、`phases.py`、`rule_agent.py`；引擎的 `forecast.py` | T36（`test_m4_app.py::TestHundredAiGames`）、`test_m4_ai.py`（15）、`test_m4_forecast.py`（6） | 候选就是引擎给出的全部合法命令，不剪枝；优先级靠分数的量级；不用 `random`；100 局零非法命令、零触发上限、全部 12 轮内终局 |
| 4.7 对局控制器 | [x] | `app/match_controller.py`、`agents.py` | `test_m4_app.py`（控制器 8 个）、T35、T40 | 六个状态（IDLE / ACTING / PRESENTING / HANDOFF / AI_TURN / FINISHED）；交接期间没有观看者；人机模式人始终是观看者；观战坐在某一方的位置上看他自己的投影；AI 的非法命令与每轮上限都有兜底 |
| 4.8 存档与回放 | [x] | `app/save_service.py`、`replay_service.py`、`tools/replay_cli.py` | T34（`test_m4_app.py::TestSave` 5、`TestReplay` 4）、`test_serialization.py` | 原子写；加载校验版本 / 规则集 / 不变量 / 哈希链末位，不做隐式迁移；回放从头重放并逐步比对哈希；全知回放只对已结束的对局开放 |
| 4.9 界面测试 | [x] | `tests/acceptance/test_ui.py`、`tests/ui_pathbot.py`、`tests/ui_secrecy.py`、`tests/ui_helpers.py`、`tools/ui_snapshot.py` | T35、T40（`test_ui.py` 12） | 三整局只靠界面走完（热座 + 快速交接、热座 + 每步交接且开着情报手册、人机），每一步核对屏上只有当前玩家该看的东西；走完后的状态哈希与不开界面跑出来的相同 |

与计划的出入：
- 计划里 AI 的文件名是 `candidates.py` / `evaluator.py` / `rule_agent.py`；实际没有单独的候选生成文件（候选就是合法命令），评分按行动种类拆成三个 `score_*.py`，局面理解在 `knowledge.py` / `nav.py`，权重单独成文件。
- 计划里界面测试只有 `test_ui.py`；实际拆成 7 个模块（不依赖 Qt 的模型与文字各一个，其余按屏 / 部件 / 主窗口分）。
- 结算屏的验收在计划里是"—"；实际按规格书 §13、§15 逐项做了断言。

信息隔离在界面这一侧的验证方式（`tests/ui_secrecy.py`，`test_ui.py`、`test_ui_battle.py`、`test_ui_widgets.py`）：

- **屏上逐步核对**：三整局里每走一步，把主窗口上所有控件的文字、悬停提示、下拉框选项都收下来，与"当前观看者不该看到的字符串"（双方手牌名、暗牌身份、摆在他面前的强化候选……由真值生成）对照，一条都不能出现；交接遮罩出现的那一刻，屏上连控件树里都不留任何一方的数据
- **内部名字**：同样的文字里不能有英文内部名（`MOVE_EXPLORE`、`smoke_bomb`、`close_combat`……）；引擎一侧 `TestEventTextIsWrittenForPlayers` 扫一整局的事件文字
- **成对对照延伸到界面模型**：改动"这个玩家看不见的东西"（对手的护盾、暗格内容），板面模型、合法命令、气泡文字不变
- **全知视图的入口只有一个**：`MatchController.spectator_view()` 在对局结束前抛错；开发菜单的全图调试在 `developer=False` 的控制器上抛错；回放服务先校验整份回放能走到终局，才提供全知视角

M4 期间由测试、截图、量尺寸和拿规格书逐条对照抓到并修掉的真实缺陷：

引擎与数据（规则本身没有变）：
- **王牌觉醒在结果里没有路线**：投影用真值判断枚举，`VictoryRoute.ACE` 的值是 0，被当成"没有路线"写成 `null`
- **历史里的哈希不覆盖"轮到谁"**：哈希在切换行动者之前算，两份只差行动者的状态有同一个哈希，回放与存档的校验发现不了"行动者错了"
- 警戒多发一条 `action_started` 事件；事件文字里的属性名是英文键（`fire/flying`）

界面：
- **结算屏的四张表叠在一起（本机 125% 缩放下）**："红方 的阵容"压在统计表的最后一行上，1280×720 下压掉了一百多像素。原因在 `Scroller`：滚动区按"高度随宽度变"的规则重新量内容时会直接改内容控件的尺寸，控件还没显示出来时这样的改动不发 Resize 事件，内容的布局就停在旧尺寸上。离屏平台（100 DPI）上各处尺寸刚好差几个像素，同一套布局检查是绿的
- **对局屏右栏的面板互相压（最小窗口 1180×700）**："结束轮次"被手牌区盖掉半截——右栏四个面板的最小高度加起来比窗口能给的多，布局被硬压。现在右栏整体在滚动区里
- **选秀槽卡里的文字重叠**（字体更大时）：槽卡高度写死 150 像素，字大了就换行、放不下。现在高度跟着文字走
- **结算屏表格的文字被截断**（125% 缩放）：列宽写死。现在按当前字体量文字宽度；右栏宽度随之定，窗口窄到会把棋盘挤到最小尺寸以下时表格区自己出横向滚动条
- **结算屏的悬停提示挂错了格**：红方的强化挂在蓝方的格上，蓝方的挂在"进化"那一行上（并排的两块用的是同一套列号）
- 规格书 §15 的统计缺了"各类 AP 消耗"与"RP"；强化只显示个数。都补上了（明细写在每一方阵容下面）
- 终局分拆分表里的分数原来写死在文字里，现在取自规则集
- 更早的一些：确认气泡关掉后文字还留着、用过的对话框留在控件树里、新对局对话框关掉之后开发模式的设置被丢掉、部署屏该调暗的格没调暗、同一暗格能从几个位置探索时界面只给得出一种、离开视野的敌人没有画"最后已知位置"、日志字号在启动时被全局样式表盖掉、屏上到处是英文内部名、气泡里不写"之后剩多少 AP"、卡牌与链接没有效果说明、规格书 §13 点名的"情报手册"没有做

值得记下的教训：

- **"看着没问题"不可靠，两个方向都不可靠**。一次是把缩小的截图读成"高亮没画出来"，查了很久，采样像素才发现画了；另一次正相反：结算屏的表叠在一起，缩小的截图里只是"看着有点挤"。读截图要放大了看，更要用数字量（谁的下沿、谁的上沿）
- **测试环境不是用户的环境**。离屏平台是 100 DPI，本机是 Windows 125%：行高差几个像素，一个只在特定尺寸下才触发的布局问题就只在用户那里出现。所以加了"把字体 DPI 调到 120、另起进程把布局检查再跑一遍"的测试，布局检查里也补了"同一个布局摆出来的控件互相重叠"与"表格里的字放不下"两类
- **放文字的地方别写死像素**：字体随屏幕缩放变大，而像素不会。按当前字体的实际宽度量，放不下就滚动
- **`setFont()` 会被全局样式表盖掉**（控件第一次显示时）：字号与粗细要走样式表
- **M3 的教训又应验了一次**：测试全绿之后拿规格书 §13 逐条对照，抓到情报手册、剩余 AP、卡牌说明、英文内部名这些测试没想到的偏差
- **写在事件过滤函数 / 槽里的异常会让进程无声无息地消失**（PyQt 对虚函数里未处理的异常直接中止进程，连 traceback 都没有）。调试脚本里的过滤函数要自己包 `try/except`，把日志写进文件
- **收尾阶段的低级错误仍然在发生**：长写入 / 长编辑的末尾带垃圾行、`old_string` 凭记忆写（行首缩进差四个空格就匹配不上）。每次写完立刻卫生检查 + 跑它的测试，没有一处活到提交

## M5 · 收尾

| 任务 | 状态 | 涉及文件 | 完成标准 | 备注 |
|---|---|---|---|---|
| 5.1 100 局 AI 冒烟 | [x]（M4 完成） | `tools/ai_batch.py` | 无非法命令/死循环/不变量违反 | T36 每次全量测试都跑；M5 只需复查并把结果写进报告 |
| 5.2 性能 | [ ] | `tests/test_perf.py` | 行动 ≤20ms、AI ≤200ms | 目前只有顺带的观测值（T36 里最长的一次 AI 决策约 37 ms，机器不空闲时量的），不是验收 |
| 5.3 打包 | [ ] | pyinstaller | 可执行文件或复现步骤 | |
| 5.4 文档 | [ ] | `README.md`、`CHANGELOG.md`、`TEST_REPORT.md` | 如实反映状态 | README 的启动 / 操作 / 存档回放已在 M4 写好；还缺规则速查与打包说明 |
| 5.5 平衡观测 | [ ] | `stats/` | 标注"未验证平衡" | 工具已就绪（CSV 含规格书 §15 的全部统计列） |

M4 留给 M5 或之后的东西（都不是规则，也不影响一局完整下完）：

- **热座"快速交接"下的信息缺口**：轮到另一位玩家时，他的日志是空的，看不到上一步对手做了什么（默认的逐步交接模式下对手的行动是实时播报给他看的，不缺这个）。
  可以给日志补上"你不在的时候发生的事"（控制器为每个玩家留一份他自己的事件，换观看者时灌进日志）
- **动画的打磨**：设计 06 §6 初稿里的施法者闪白、击倒淡出、拾取时遮罩淡出、天气的全屏色调等都没有做，现在只有滑动、特效图、飘字、横幅（差别记在该文档里）
- **150% 及以上的屏幕缩放**只在"字体放大 20% 的离屏环境"里自动检查过，没有在真实的 150% 显示器上看过
- 结算屏的明细在 1600×900、125% 缩放下要往下滚几十像素才看全（窗口再高一些就不用）

## 遗留问题与决定记录

| 日期 | 事项 | 结论 |
|---|---|---|
| 2026-11-27 | 设计文档集完成 | `docs/design/00–07` + `DEVELOPMENT_PLAN.md`；裁定见 `05_RULINGS.md` |
| 2026-11-28 | 用户确认开工 | `git init` 开启；R-01（0 伤害仍反击）、R-02（免费行动上限不约束战斗惯性）按默认 |
| 2026-11-28 | M0 完成 | 78 个测试通过。地图 8 件道具按规则书固定（全局无放回分给两侧），`04A` §2.3 已修正 |
| — | 实现注意 | `Ruleset` 拆成独立模块 `core/data/ruleset.py`（`DataError` 也定义在这里）；校验函数在 `validate.py` / `validate_content.py`，与设计文档 0.3 节的目录略有出入 |
| 2026-11-28 | M1 完成 | 114 个测试通过；T01–T11 全部落地 |
| — | 临时收尾（**已由 M3 替换**） | M1–M2 期间第 12 轮结束时若无人获胜，按 `DRAW` + `MAX_ROUNDS_UNSCORED` 结束；现在是正式的终局评分（T33） |
| — | RNG 顺序修订 | 初始伙伴在**选秀结束时**抽取（玩家要在部署前知道自己用谁），不是双方提交部署之后；`04A` §1 已同步 |
| — | 新增裁定 R-21 | 可疑格（草丛/烟雾）总是可以侦察，是否藏着敌人只有执行时才知道；对已清理且无隐藏单位的格侦察得到"无反应"，AP 照付 |
| — | 新增裁定 R-22 | 玩家确知为空的暗格可以走进去，踏上后该空格公开清理 |
| 2026-11-28 | M2 完成 | 197 个测试通过；T12–T21、T28、T37 与 T39 的执行部分全部落地；新增裁定 R-23–R-34 |
| — | 规则数据变更 | 三处（烟雾时长、两个移动加成效果的作用对象），全部记在 `CHANGELOG.md`；`rulesetHash` 随之变化 |
| — | 实现注意 | 效果执行器没有单独的 `effects.py`，拆在 `combat_pipeline.py`（逐目标与一次性效果）和 `combat_effects.py`（格内容、推动、护盾等） |
| — | 测试夹具注意 | 用 `set_active` 之类直接改真值摆完局面后要调 `refresh_vision()`，否则新放的敌人"不可见"，只能指向它的技能会被拒 |
| — | 代码整理 | 清掉 37 个未使用的导入与两处 M1 遗留的文件尾 `__all__`（`actions.py`、`projection_setup.py`）；行为不变
| — | 留给后续里程碑 | 拦截自动触发开关属于玩家规则设置（`state.intercept_enabled`），切换入口在 M4 的设置界面；其变更需随存档/回放保存 |
| 2026-11-29 | M3 完成 | 321 个测试通过；T22–T27、T29–T33、T38 与 T39 的卡牌 / 强化 / 融合执行部分全部落地；新增裁定 R-35–R-54 |
| — | 规则数据变更 | 只有一处：`augments.json` 的 18 个强化各加 `desc` 说明文字（显示用）。数值与逻辑都没动，但 `rulesetHash` 仍然随之变化（`1f43e4cb…` → `907ac879…`）；目前还没有存档 / 回放依赖旧值 |
| — | 实现注意 | 模块比设计文档切得细：校验器拆出 `validator_cards.py` / `validator_growth.py` / `validator_meta.py`，执行器拆出 `handlers_systems.py` / `handlers_choice.py`，合法命令枚举拆出 `candidates_systems.py` / `candidates_choice.py`；进化 / 辉石 / 专精 / 学习机在 `systems/develop.py`（设计里并在 `growth.py`）；全灭与到期判定在 `systems/endgame.py`；"位置 / 生命 / 控制变化后重算控制并取消失效宣言"统一走 `systems/stability.py` |
| — | 实现注意 | 护盾、警戒、移动加成、`exposed` 在下一轮**轮始**清零（设计写在轮末）；两者之间没有任何结算，效果相同（R-51）。副作用：对局结束后的最终状态里还留着最后一轮的这些值 |
| — | 留给 M4 | 强化三选一 / 裂隙 / 战斗惯性的选择对话框，`augments.json` 里 `desc` 的显示；`CHOOSE` 命令格式见 `01_ARCHITECTURE.md` 第 7 节 |
| — | 留给 M5 | 平衡性没有做任何验证。随机对局里几乎只有"第 12 轮评分"和偶尔的"遗迹霸权"，另外三条路线的数值是否可达，要等 AI 对 AI 的批量统计 |
| — | 测试夹具注意 | `Harness.act()` 默认替双方自动走完选择阶段（挑影响最小的选项）；要检验 `AUGMENT_CHOICE` / `PENDING_CHOICE` 本身的测试先设 `h.auto_choices = False`。夹具直接摆局面后要调 `refresh_vision()` |
| 2026-11-29 | M4 完成 | 477 个测试通过；T34–T36、T40 落地；版本 `0.4.0`。没有新增裁定 |
| — | 规则数据变更 | `cards.json`（11 张卡）与 `fusions.json`（6 个链接）各加 `desc` 说明文字（显示用），并定为必填。数值与逻辑没动，`rulesetHash` 仍然变化（`907ac879…` → `6ea6d725…`） |
| — | 引擎行为变化 | 历史里的哈希改在切换行动者之后算；`GUARD` 不再多发一条 `action_started`；修复王牌路线在投影里为 `null`；事件文字里的属性名改为中文。规则本身没有变，详见 `CHANGELOG.md` |
| — | 实现注意 | 对局选项（双方的自动拦截开关）只能在建局时设定：它参与状态哈希，随存档与回放保存（`RulesEngine.new_game(registry, seed, options)`）。合法命令连同费用的入口是 `command_options`（`CommandOption`），界面与 AI 都只用它 |
| — | 实现注意 | 模块与设计文档的出入：AI 没有 `candidates.py`（候选就是合法命令），评分拆成 `score_map / score_combat / score_support`；界面里不依赖 Qt 的部分单独成模块；统计记账在 `core/model_game.py` 的 `PlayerStats`（设计写的是 `core/stats.py`）。设计 01、06、07 已按实际修订；06 §6 的动画表如实写了哪些没做 |
| — | 待用户定 | 热座默认的交接方式：现在默认"每走一步，设备交给对手看一遍播报再交回"，"快速交接"是可选项。要不要把默认反过来，等试玩之后定 |
| — | 留给 M5 | 性能测量、打包、平衡统计（更大批量）；上面列的几件打磨（快速交接下的日志、动画、150% 缩放实测） |
| 2026-12-12 | 界面重构 | 按《战棋 UI 重构方案》（`~/poke/PokeNexus_UI/UI优化方案.md`，P0–P2 与棋盘视觉体系）改排选秀 / 部署 / 对局三个屏与棋盘绘制：新色板、角框 + 描边的操作标记、左右阵容对照的选秀、三步框 + 分组名单的部署、三列对局（左栏名单与胜利进度 / 中间棋盘 / 右栏操作台）、横排卡牌手牌、顶栏 AP 分段条。规则数据、引擎、命令与投影没动，`rulesetHash` 不变；部署屏不再整片调暗棋盘。详见 `CHANGELOG.md`；测试记录在 `TEST_REPORT.md` 第 8 节 |
| 2026-12-13 | 网页版 | `python serve.py`（默认 127.0.0.1:30100）：标准库 HTTP 服务 + 单页前端，复用引擎与投影的全部非 Qt 层；人机 / 热座 / 观战；页面只提交合法命令的编号（revision 过期作废）；棋子图按白名单从素材仓原样出、浏览器解码。新增 `nexus/web/` 与 `serve.py`；`skill_line`、`MOVEMENT_NAMES` 下沉到 `view_model`（桌面行为不变）。设计 `docs/design/08_WEB_UI.md`；测试 `TEST_REPORT.md` 第 9 节 |
