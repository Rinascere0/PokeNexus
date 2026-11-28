# 开发台账

> 跨会话的唯一进度来源。每完成一个任务就更新这里：状态、涉及文件、对应测试、遗留问题。状态取值：`[ ]` 未开始 · `[~]` 进行中 · `[x]` 完成 · `[!]` 受阻（写明原因）。
> 任务定义见 `DEVELOPMENT_PLAN.md` 第 3 节；规则细节见 `design/`。

## 当前状态

- 阶段：**M0、M1 完成**，M2 未开始
- 全量测试：`python -X utf8 -m unittest discover -s tests -t .`（在工程根目录运行；`-X utf8` 避免中文在 GBK 控制台乱码；单跑一个文件用 `-p "test_m1_actions.py"`）。当前 **114 个用例通过**
- 跑单个测试模块不要加 `-I`（隔离模式会把当前目录移出 import 路径）
- 下一步：M2 · 任务 2.1 强袭与内容结算
- 用户已确认（2026-11-28）：`git init` 开启；R-01、R-02 按默认裁定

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

## M2 · 战斗

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 2.1 强袭与内容结算 | [ ] | `engine/handlers.py` | T12、T13 | |
| 2.2 目标解析 | [ ] | `systems/targeting.py` | 形状单测 | |
| 2.3 效果执行器 | [ ] | `systems/effects.py` | T39 扩展 | |
| 2.4 伤害公式 | [ ] | `systems/damage.py` | T14–T17 | |
| 2.5 防御与异常 | [ ] | `systems/status.py` | T18、T21 | |
| 2.6 反应 | [ ] | `systems/reaction.py` | T19 | |
| 2.7 范围与暗格 | [ ] | `systems/targeting.py` | T20 | |
| 2.8 推动、场地、天气 | [ ] | `systems/environment.py` | T28 | |
| 2.9 延迟技能 | [ ] | `engine/round_system.py` | T37 | |
| 2.10 击倒与奖励钩子 | [ ] | `systems/damage.py`、`systems/growth.py` | 贯穿 | |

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
