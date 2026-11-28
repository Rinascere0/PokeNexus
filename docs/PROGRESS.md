# 开发台账

> 跨会话的唯一进度来源。每完成一个任务就更新这里：状态、涉及文件、对应测试、遗留问题。状态取值：`[ ]` 未开始 · `[~]` 进行中 · `[x]` 完成 · `[!]` 受阻（写明原因）。
> 任务定义见 `DEVELOPMENT_PLAN.md` 第 3 节；规则细节见 `design/`。

## 当前状态

- 阶段：**M0、M1、M2 完成**，M3 未开始
- 全量测试：`python -X utf8 -m unittest discover -s tests -t .`（在工程根目录运行；`-X utf8` 避免中文在 GBK 控制台乱码；单跑一个文件用 `-p "test_m2_basic.py"`）。当前 **206 个用例通过**
- 跑单个测试模块不要加 `-I`（隔离模式会把当前目录移出 import 路径）
- 随机对局冒烟（战斗全覆盖）：`python tools/random_smoke.py 150 500` → 150 局完整对局，零崩溃、零事件泄露（`test_m2_visibility` 保留 3 局作回归）
- 源码卫生检查：`python tools/lint_source.py`（未使用的导入、文件尾残留、`ElementType.NORMAL` 假值判断等）；`tests/test_source_hygiene.py` 同时断言仓库干净、且检查器对每类残留都抓得到
- 下一步：M3 · 任务 3.1 卡牌
- 用户已确认（2026-11-28）：`git init` 开启；R-01、R-02 按默认裁定
- **新增待用户过目的裁定**：R-25（水系直线技能的潮湿落在射线覆盖的每一格），见 `design/05_RULINGS.md`

## M0 · 地基 —— 已完成

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 0.1 工程骨架 | [x] | `run.py`、`nexus/__init__.py`、`requirements.txt`、`.gitignore` | `run.py --selftest` | 界面入口留到 M4，当前 `run.py` 不带参数会因缺 `presentation.app` 报错，属预期 |
| 0.2 枚举与常量 | [x] | `core/enums.py`、`core/constants.py` | `tests/core/test_constants.py`（14） | `ActionKind` 实为 **24** 种（规格 21 + DRAFT_PICK + DEPLOY + EMERGENCY_WAKE），文档已同步 |
| 0.3 PCG32 | [x] | `core/rng.py` | `tests/core/test_rng.py`（15） | 参考向量与官方演示一致 |
| 0.4 数据文件 | [x] | `core/data/json/` 8 个 JSON + `manifest.json` | `tools/validate_data.py` | 校验器抓到 3 处录入错误并已修正：漏录能量球/高速移动；翅膀攻击错给火恐龙 |
| 0.5 数据注册表 | [x] | `core/data/defs.py`、`ruleset.py`、`validate.py`、`validate_content.py`、`registry.py` | `tests/test_data.py`（T39 数据部分，34） | `Ruleset` 是"原始字典 + 类型化属性"包装类 |
| 0.6 素材管线 | [x] | `tools/build_assets.py` → `assets/`（2.6MB，31 条带图 1541 帧 + 31 图标 + 18 特效） | `tests/test_assets.py`（8，含重复构建逐字节一致） | |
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
| 1.10 探索与唤醒 | [x] | `engine/explore.py`、`engine/handlers.py`、`systems/growth.py`（仅 XP/RP 发现奖励）、`systems/cards.py`（仅抽牌） | T10、T11 | **探索裂隙目前返回 `NOT_IMPLEMENTED`**（裂隙强化属于 M3），如实拒绝而不是假装成功 |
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
| 2.8 推动、场地、天气 | [x] | `systems/environment.py`、`combat_effects.py` | T28 + 五种场地（`test_m2_env`） | **天气目前只能由测试直接设置**：求雨/大晴天是卡牌，M3 接入 |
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

## M3 · 系统闭环

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 3.1 卡牌 | [ ] | `systems/cards.py` | T22 | |
| 3.2 成长 | [ ] | `systems/growth.py` | T23、T24 | |
| 3.3 强化 | [ ] | `systems/augments.py` | T25、T26 | |
| 3.4 融合 | [ ] | `systems/fusion.py` | T27 | |
| 3.5 控制 | [ ] | `systems/control.py` | T29 | |
| 3.6 胜利 | [ ] | `systems/victory.py` | T30–T33 | |
| 3.7 紧急唤醒 | [ ] | `engine/handlers.py` | T38 | |
| 3.8 完整轮流程 | [ ] | `engine/round_system.py` | 全量回归 + `test_invariants.py` | |

## M4 · 可玩

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 4.1 界面骨架 | [ ] | `presentation/app.py`、`main_window.py`、`theme.py`、`assets.py` | 离屏启动 | |
| 4.2 选秀屏与部署屏 | [ ] | `screens/draft_screen.py`、`deploy_screen.py`、`handoff_screen.py` | 冒烟 | |
| 4.3 对局屏 | [ ] | `board/*`、`panels/*`、`screens/battle_screen.py` | 截图核对 | |
| 4.4 选择对话框与动画 | [ ] | `animator.py`、对话框 | 动画关闭结果一致 | |
| 4.5 结算屏 | [ ] | `screens/result_screen.py` | — | |
| 4.6 规则 AI | [ ] | `ai/candidates.py`、`evaluator.py`、`rule_agent.py` | T36 | |
| 4.7 对局控制器 | [ ] | `app/match_controller.py`、`agents.py` | 人机/热座走完一局 | |
| 4.8 存档与回放 | [ ] | `app/save_service.py`、`replay_service.py` | T34 | |
| 4.9 界面测试 | [ ] | `tests/acceptance/test_ui.py` | T35、T40 | |

## M5 · 收尾

| 任务 | 状态 | 涉及文件 | 完成标准 | 备注 |
|---|---|---|---|---|
| 5.1 100 局 AI 冒烟 | [ ] | `tools/ai_batch.py` | 无非法命令/死循环/不变量违反 | |
| 5.2 性能 | [ ] | `tests/test_perf.py` | 行动 ≤20ms、AI ≤200ms | |
| 5.3 打包 | [ ] | pyinstaller | 可执行文件或复现步骤 | |
| 5.4 文档 | [ ] | `README.md`、`CHANGELOG.md`、`TEST_REPORT.md` | 如实反映状态 | |
| 5.5 平衡观测 | [ ] | `stats/` | 标注"未验证平衡" | |

## 遗留问题与决定记录

| 日期 | 事项 | 结论 |
|---|---|---|
| 2026-11-27 | 设计文档集完成 | `docs/design/00–07` + `DEVELOPMENT_PLAN.md`；裁定见 `05_RULINGS.md` |
| 2026-11-28 | 用户确认开工 | `git init` 开启；R-01（0 伤害仍反击）、R-02（免费行动上限不约束战斗惯性）按默认 |
| 2026-11-28 | M0 完成 | 78 个测试通过。地图 8 件道具按规则书固定（全局无放回分给两侧），`04A` §2.3 已修正 |
| — | 实现注意 | `Ruleset` 拆成独立模块 `core/data/ruleset.py`（`DataError` 也定义在这里）；校验函数在 `validate.py` / `validate_content.py`，与设计文档 0.3 节的目录略有出入 |
| 2026-11-28 | M1 完成 | 114 个测试通过；T01–T11 全部落地 |
| — | 临时收尾（M3 替换） | 第 12 轮结束时若无人获胜，目前按 `DRAW` + `MAX_ROUNDS_UNSCORED` 结束。这不是规则结果，终局 VP 评分在 M3 实现 |
| — | RNG 顺序修订 | 初始伙伴在**选秀结束时**抽取（玩家要在部署前知道自己用谁），不是双方提交部署之后；`04A` §1 已同步 |
| — | 新增裁定 R-21 | 可疑格（草丛/烟雾）总是可以侦察，是否藏着敌人只有执行时才知道；对已清理且无隐藏单位的格侦察得到"无反应"，AP 照付 |
| — | 新增裁定 R-22 | 玩家确知为空的暗格可以走进去，踏上后该空格公开清理 |
| 2026-11-28 | M2 完成 | 197 个测试通过；T12–T21、T28、T37 与 T39 的执行部分全部落地；新增裁定 R-23–R-34 |
| — | 规则数据变更 | 三处（烟雾时长、两个移动加成效果的作用对象），全部记在 `CHANGELOG.md`；`rulesetHash` 随之变化 |
| — | 实现注意 | 效果执行器没有单独的 `effects.py`，拆在 `combat_pipeline.py`（逐目标与一次性效果）和 `combat_effects.py`（格内容、推动、护盾等） |
| — | 测试夹具注意 | 用 `set_active` 之类直接改真值摆完局面后要调 `refresh_vision()`，否则新放的敌人"不可见"，只能指向它的技能会被拒 |
| — | 代码整理 | 清掉 37 个未使用的导入与两处 M1 遗留的文件尾 `__all__`（`actions.py`、`projection_setup.py`）；行为不变
| — | 留给后续里程碑 | 拦截自动触发开关属于玩家规则设置（`state.intercept_enabled`），切换入口在 M4 的设置界面；其变更需随存档/回放保存 |
