# 00 · 总览与技术基线

> 本文件是 PokéNexus 设计文档集的入口。配套：`RULEBOOK.md` V2.1（玩家规则）、`DEVELOPMENT_SPEC.md` V2.1（机器可执行解释）。数据与规则以这两份为唯一来源。

## 1. 项目定位

实现《宝可梦超融合》完整标准原型的 **Python + PyQt5 桌面版**：从选秀开始，经秘密部署、12 轮交替行动，打到胜负结算。包含双人热座、规则 AI、存档、回放、自动化测试。范围不缩水（9×9、每方 6 只、12 轮、全部 31 形态 / 42 技能 / 11 卡牌 / 18 强化 / 6 融合链接）。

## 2. 事实基线（已在本机核实，2026-11-27）

| 项 | 实测结果 | 对设计的影响 |
|---|---|---|
| 解释器 | `D:\Anaconda3\envs\py37\python.exe` · Python 3.7.13 | 可用 dataclass / f-string / `typing`；**不可用** 海象运算符、`functools.cached_property`、PEP 585 泛型、PEP 604 联合类型 |
| GUI | PyQt5 5.15.6 · Qt 5.15.2（无 PyQt6） | 全部界面用 PyQt5；`windows` 平台插件正常启动 |
| 图像 | Pillow 9.5.0；Qt 自带 GIF/PNG 解码；`QMovie` 可读动图 | 起初构建期用 Pillow 抽帧成条带图；**2026-12-07 起运行期用 Qt 逐帧读动图，没有构建期，也不依赖 Pillow**（06_UI_DESIGN 第 7 节） |
| 打包 | pyinstaller 5.13.0 | M5 可产出单目录可执行文件 |
| 测试 | **无 pytest** | 测试框架定为标准库 `unittest`（`python -m unittest discover`） |
| 字体 | 有 Microsoft YaHei UI、Segoe UI、Consolas | 界面字体栈：`Microsoft YaHei UI` → `Segoe UI`；等宽 `Consolas` |
| 屏幕 | 1920×1080，DPR 1.0 | 目标分辨率 1920×1080，向下兼容 1280×720 |
| 控制台 | 默认 GBK，直接打印中文会乱码 | 命令行工具统一 `sys.stdout.reconfigure(encoding="utf-8")` 或只输出英文 |
| 工程目录 | `D:\workspace\PokeNexus`，当前仅有 `docs/`，**非 git 仓库** | 全新工程；建议 M0 时 `git init`（需用户同意） |

## 3. 素材库清单（`D:\PythonProjects\Pokemon_Battle_Env\resource`）

| 目录 | 内容 | 本项目取用 |
|---|---|---|
| `pkm/<name>.gif` | 正面动态像素图（Showdown 风格），20–106 帧，30/40ms 每帧，尺寸 32×52 ~ 133×140 | 31 个形态的正面图 → 棋子动画 |
| `pkm/back/<name>.gif` | 背面动态图 | 备用（暂不入包，保持包体精简） |
| `icon/<name>.png` | 小图标 14×18 ~ 35×29 | 选秀卡、单位面板、手牌、日志 |
| `fx/fx_assets/<Type>/*.png` | 18 属性各 1 张特效图 | 技能/属性动画 |
| `bg.png` (549×451) | 竞技场背景 | 主菜单 / 对局背景（放大压暗） |
| `avatar.png` (664×672) | 精灵球图标 | 应用图标 |
| `icon.zip`、`pkm.zip` | 压缩包 | 不取用 |
| `fx/1.py` | 下载脚本 | 不取用、不运行 |

需要的 31 个形态（英文文件名即 species_id 的素材名）全部存在：pikachu/raichu，charmander/charmeleon/charizard，squirtle/wartortle/blastoise，bulbasaur/ivysaur/venusaur，pidgey/pidgeotto/pidgeot，snorlax，gastly/haunter/gengar，riolu/lucario，magikarp/gyarados，ralts/kirlia/gardevoir，eevee/flareon/vaporeon/jolteon，onix/steelix。

取用方式（2026-12-07 起）：宝可梦的图不复制进本工程，运行时直接从素材仓读。素材仓是仓库 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)，本仓库以子模块挂它（`resource/assets`）；被别的程序接住时由宿主指给它。进 `assets/` 的只有本工程自己的 20 张图（`fx/` 下 18 张属性图、`ui/bg.png`、`ui/app_icon.png`）。地形格、UI 图标无现成素材，用 QPainter 程序化绘制。

以前的做法是把需要的文件用 `tools/build_assets.py` 抽成条带图和小图标复制进 `assets/`（2.6MB，31 条带图 1541 帧）；条带图带着旧版 Pillow 解码留下的残影，换了解码器就对不上，所以去掉了，连同那个脚本和 `assets/manifest.json`（`CHANGELOG.md` 的 Unreleased）。

## 4. 技术栈替换说明（规格书面向 Unity，本项目改为 Python）

规格书第 1、3、16、17 节描述的是 Unity/C# 落地方式。本项目**保留其全部架构意图与验收标准**，只替换实现载体：

| 规格书条目 | Unity/C# 原文 | 本项目等价物 |
|---|---|---|
| 规则核心 | 纯 C#，`Core.asmdef` 禁止引用 UnityEngine | `nexus.core` 纯 Python，禁止 import PyQt5；由 `tests/test_isolation.py` 做 AST 扫描强制 |
| 数据 | `StreamingAssets/Nexus/*.json` + JsonUtility | `nexus/core/data/json/*.json` + 标准库 `json` |
| 随机 | PCG32 C# 实现 | `nexus/core/rng.py` 同算法（显式 64 位掩码） |
| 序列化 | DTO + JsonUtility，字典转排序数组 | dataclass → `dict` → `json.dumps(sort_keys=True)` |
| 状态哈希 | 稳定序列化 + SHA256 | 同（UTF-8、键排序、集合先排序） |
| 表现层 | UGUI、Canvas Scaler、BoardView 等 | PyQt5 Widgets：自绘 `BoardView(QWidget)` + 布局与样式表 |
| 动画 | 动画事件队列，结束后启用输入 | `Animator`（QTimer 驱动）消费同一事件队列，不回写规则状态 |
| AI | `IGameAgent.Decide(PlayerView, ...)` | `nexus.ai.base.IGameAgent.decide(view, definitions) -> GameAction` |
| 单元测试 | Unity Test Framework EditMode | `unittest`（`tests/`） |
| PlayMode UI 测试 | Unity PlayMode | `QT_QPA_PLATFORM=offscreen` 下的界面冒烟测试 |
| 批处理命令 | `-batchmode -runTests` | `python -m unittest discover -s tests`；`tools/ai_batch.py` |
| 打包 | Windows 构建 | `pyinstaller run.py`（M5） |
| 性能目标 | 单行动 ≤20ms，AI 决策 ≤200ms | 同一目标，由 `tests/test_perf.py` 粗测守门 |

规格书中与引擎绑定的词汇（MonoBehaviour、协程、asmdef、Scene）一律不适用。其余章节（状态、数据契约、RNG、状态机、情报隔离、战斗、成长、控制与胜利、存档回放、验收矩阵 T01–T40、里程碑 M1–M5）**逐条有效**。

## 5. 硬约束（任何阶段都不得违反）

1. **禁止占位逻辑冒充完成**。未实现的功能在 `TEST_REPORT.md` 的"未实现项"中如实列出。
2. **不得缩水范围**。不缩成 7×7，不删核心系统，可分阶段交付但以完整范围验收。
3. **数据唯一来源**是规则书表格。不从宝可梦正作推断任何数值或机制；Mega、极巨化、特性等不在原型生效。
4. **规则核心纯净**：`nexus.core` 无 Qt、无 `random` 模块、无 `time`、无浮点伤害、无文件 I/O（序列化除外，且只接收路径字符串）。
5. **确定性**：同 seed + 同命令序列 ⇒ 每个事务后状态哈希完全一致。所有随机只经 `PCG32`。
6. **情报隔离**：表现层与 AI 只能拿到 `PlayerView`。校验是 `(PlayerView, GameAction)` 的纯函数，拒绝码不得泄露隐含对象。
7. **规则与表现分离**：动画、音效、界面时序不得改变规则结果。
8. 平衡数值全部放 `ruleset.json`，调整须记入 `CHANGELOG.md`。
9. 遇到规则书与规格书冲突，以规格书的明确边界为准，并登记到 `05_RULINGS.md`。

## 6. 编码约定

- 语言：Python 3.7，全仓库 UTF-8，文件头不写编码注释；核心模块必须带类型注解。
- 命名：模块/函数/变量 `snake_case`，类 `CapWords`，常量 `UPPER_SNAKE`；规则数据 ID 一律稳定 `snake_case`，显示名只用于界面。
- 枚举统一用 `IntEnum`（便于比较与排序）；序列化时写枚举**名**而非整数值，避免日后增删枚举成员导致旧存档错位。
- 状态模型用 `@dataclass`，可变默认值一律 `field(default_factory=...)`。
- 集合：规则相关的集合迭代前必须 `sorted()`（Python 字符串 set 的迭代顺序受哈希随机化影响，会破坏确定性）。能用电 list/电 tuple 就不用 set。
- 禁止在规则逻辑中使用 `hash()`、`id()`、`__dict__` 顺序假设；序列化固定 `sort_keys=True`。
- 错误码：大写蛇形字符串（见 `01_ARCHITECTURE.md` 第 8 节），对玩家可见、可测试。
- 测试：一个验收场景对应一个测试方法，方法名带矩阵编号，如 `test_T14_thunder_shock_vs_squirtle`；断言精确到字段值，不只断言"没抛异常"。
- 日志：核心不打日志；应用层用 `logging`，界面日志面板从事件流渲染，不复用 logging。
- 文档与注释用中文；标识符用英文。

## 7. 版本号

- 工程 `nexus/__init__.py` 的 `__version__`：`0.x.y` 开发期；M5 交付为 `1.0.0`。
- 数据 `schemaVersion = 1`；规则集 `rulesetVersion = "2.1"`。存档与回放校验 `rulesetHash`，不匹配即拒绝加载，不做隐式迁移。
