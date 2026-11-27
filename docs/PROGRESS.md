# 开发台账

> 跨会话的唯一进度来源。每完成一个任务就更新这里：状态、涉及文件、对应测试、遗留问题。状态取值：`[ ]` 未开始 · `[~]` 进行中 · `[x]` 完成 · `[!]` 受阻（写明原因）。
> 任务定义见 `DEVELOPMENT_PLAN.md` 第 3 节；规则细节见 `design/`。

## 当前状态

- 阶段：**M0 完成**，M1 未开始
- 全量测试：`python -m unittest discover -s tests -t .`（在工程根目录运行；需 `-X utf8` 否则中文报错信息在 GBK 控制台乱码）
- 下一步：M1 · 任务 1.1 状态模型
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

## M1 · 核心与建局

| 任务 | 状态 | 涉及文件 | 测试 | 备注 |
|---|---|---|---|---|
| 1.1 状态模型 | [ ] | `core/model.py`、`engine/serialization.py`、`engine/hashing.py` | `tests/test_serialization.py` | |
| 1.2 引擎骨架 | [ ] | `engine/rules_engine.py`、`core/events.py`、`core/actions.py` | T05、T06 | |
| 1.3 选秀 | [ ] | `engine/setup.py` | T02 | |
| 1.4 部署与布局 | [ ] | `engine/setup.py` | T03 | |
| 1.5 校验器与费用 | [ ] | `engine/validator.py`、`costs.py`、`preview.py` | T04 | |
| 1.6 轮始/轮末基础 | [ ] | `engine/round_system.py` | T04、T06 | |
| 1.7 移动 | [ ] | `systems/board.py`、`systems/movement.py` | T07、T08 | |
| 1.8 视野与情报 | [ ] | `systems/visibility.py`、`systems/intel.py` | T09 | |
| 1.9 投影 | [ ] | `engine/projection.py` | T09 | |
| 1.10 探索与唤醒 | [ ] | `engine/handlers.py` | T10、T11 | |
| 1.11 测试夹具 | [ ] | `tests/helpers.py` | — | 后续战斗测试都依赖 |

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
