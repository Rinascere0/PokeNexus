# 测试报告

> 只记录真实运行过的结果。每个里程碑结束时更新一次；没实现的、没验证的、测试覆盖不到的，都如实列在后面。
>
> 最近一次运行：2026-11-29（M3 结束）。Windows 10，Python 3.7.13，解释器 `D:\Anaconda3\envs\py37\python.exe -X utf8`，在工程根目录执行。

## 1. 总览

| 检查 | 命令 | 结果 |
|---|---|---|
| 全量单元 / 验收测试 | `-m unittest discover -s tests -t .` | **321 个用例全部通过**（0 失败、0 错误、0 跳过），27 个测试模块，约 30 秒 |
| 源码卫生检查 | `tools/lint_source.py` | 通过 |
| 数据校验与清单 | `tools/validate_data.py` | 通过；`rulesetHash` 为 `907ac879…` |
| 随机对局冒烟 · 纯随机 | `tools/random_smoke.py 200 1000 uniform` | 200 局完整对局（seed 1000–1199），**0 问题**。全部走到第 12 轮：靠终局分分出 157 局，平分后比剩余 HP 41 局，平局 2 局 |
| 随机对局冒烟 · 进取策略 | `tools/random_smoke.py 140 3100 greedy` | 140 局（seed 3100–3239），**0 问题**。终局评分 133 局（终局分 127、存活单位数 1、剩余 HP 5），**以仪式结束 7 局** |

"0 问题"指：没有崩溃、没有合法命令被拒绝、没有不变量违反（引擎在每个事务提交前自己断言）、没有信息泄露（每一步的全部真值事件都为双方各渲染一次，再对照真值检查）。

纯随机对局**从来不会**以仪式或全灭结束——随机走的玩家几乎凑不齐宣言条件。所以冒烟工具有第二种"进取"策略（偏好宣言、占领遗迹、攻击、走向遗迹），回归测试里也放了两局以仪式结束的随机对局（seed 3173、3107）。

## 2. 各模块用例数

| 文件 | 内容 | 用例 |
|---|---|---:|
| `tests/core/test_constants.py` | M0 常量 | 14 |
| `tests/core/test_rng.py` | M0 PCG32 随机数 | 15 |
| `tests/test_data.py` | M0 数据加载与校验（T39 数据部分） | 36 |
| `tests/test_assets.py` | M0 素材管线 | 8 |
| `tests/test_isolation.py` | M0 隔离守卫（`core` 不依赖 Qt / random / time） | 7 |
| `tests/acceptance/test_m1_setup.py` | M1 建局：T01–T03 | 6 |
| `tests/acceptance/test_m1_actions.py` | M1 费用、移动、视野、探索：T04–T11 | 9 |
| `tests/acceptance/test_m1_intel.py` | M1 情报等级与线索 | 8 |
| `tests/test_serialization.py` | M1 序列化、哈希；M3 起含"选择阶段中间存档"的往返 | 17 |
| `tests/acceptance/test_m2_basic.py` | M2 强袭、格内容、伤害公式：T12–T17 | 12 |
| `tests/acceptance/test_m2_defense.py` | M2 护盾、守住、异常、反应：T18、T19、T21 | 13 |
| `tests/acceptance/test_m2_area_status.py` | M2 范围与暗格：T20 | 8 |
| `tests/acceptance/test_m2_env.py` | M2 推动、场地、天气、连锁、延迟技能：T28、T37 | 17 |
| `tests/acceptance/test_m2_rules.py` | M2 战斗命令的拒绝条件 | 9 |
| `tests/acceptance/test_m2_skills.py` | M2 42 个技能逐个执行（T39 执行部分） | 3 |
| `tests/test_targeting.py` | M2 六种形状的目标解析 | 12 |
| `tests/acceptance/test_m2_visibility.py` | M2 事件可见性 + 3 局随机对局 | 7 |
| `tests/test_source_hygiene.py` | M2 源码卫生检查器（含"检查器抓得到残留"的自测） | 8 |
| `tests/acceptance/test_m3_cards.py` | M3 卡牌与弃牌转换：T22 | 9 |
| `tests/acceptance/test_m3_growth.py` | M3 进化、辉石、专精、学习机：T23、T24 | 7 |
| `tests/acceptance/test_m3_growth_sources.py` | M3 XP / RP 来源、余量、RP 公开下界 | 9 |
| `tests/acceptance/test_m3_augments.py` | M3 强化流程、裂隙、共同进退、第六感：T25、T26 | 13 |
| `tests/acceptance/test_m3_augment_effects.py` | M3 其余 16 个强化，外加"数据里每个强化都有实现" | 22 |
| `tests/acceptance/test_m3_fusion.py` | M3 融合链接：T27 | 14 |
| `tests/acceptance/test_m3_control.py` | M3 遗迹控制、紧急唤醒：T29、T38 | 11 |
| `tests/acceptance/test_m3_victory.py` | M3 四条路线、全灭、终局评分：T30–T33 | 16 |
| `tests/acceptance/test_m3_visibility.py` | M3 信息隔离 + 2 局以仪式结束的随机对局 | 11 |
| **合计** | 27 个模块 | **321** |

## 3. 测试矩阵 T01–T40 的落地情况

| 状态 | 测试 |
|---|---|
| 已落地，断言到具体字段 | T01–T33、T37、T38 |
| 部分落地 | T39：数据加载与校验，以及 42 个技能、11 种卡、18 个强化、6 种链接的执行；界面部分没有 |
| 未开始（属于 M4） | T34 存档 / 回放、T35 热座交接、T36 AI 完整对局、T40 UI 主流程 |

T34 的一个前置条件已经有了测试：在"强化三选一""裂隙待选择""战斗惯性待选择"三种中间状态存档再读档，之后每一步的状态哈希都与原引擎一致（`test_serialization.py`）。

## 4. 没有被验证的东西

- **界面、AI、存档与回放**：尚未实现（M4）。
- **性能指标**（单行动 ≤ 20 ms、AI 决策 ≤ 200 ms）**与打包**：尚未测量（M5）。目前只知道全量 321 个用例约 30 秒，随机对局平均每局不到 1 秒。
- **平衡性**：数值照规则书录入，没有做任何对局统计。
- **全灭结束**：随机对局里从未出现，只有定向测试（T32）保证。
- **随机对局走不到、只靠定向测试的事件**：预知未来（`delayed_*`）、元素连锁、警戒触发、隐藏敌人相邻时的共鸣失败、技能替换、移动撞上隐藏敌人。
- **裁定 R-51**（护盾、警戒等的清理放在下一轮轮始）是结构性约定，没有单独的用例。
- **测试不能证明"符合规则书"**：M3 收尾时测试已全绿，再拿规则书原文逐条对照实现，仍然发现两处测试没想到的偏差（见 `docs/PROGRESS.md`）。以后每个里程碑收尾都保留这一步自查，但它同样不是系统性的保证。

## 5. 历史记录

| 里程碑 | 日期 | 用例数 | 说明 |
|---|---|---|---|
| M0 地基 | 2026-11-28 | 78 | 数字取自 `docs/PROGRESS.md` 当时的记录 |
| M1 核心与建局 | 2026-11-28 | 114 | 同上 |
| M2 战斗 | 2026-11-28 | 197（收尾整理后 206） | 同上 |
| M3 系统闭环 | 2026-11-29 | 321 | 从 M3 起每次里程碑结束都按本文件逐项运行并记录 |
