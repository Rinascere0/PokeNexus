# 变更记录

本文件记录**规则数据**（`nexus/core/data/json/`）与对外行为的变更。采用"未发布"累积的方式，
每个里程碑合并进 `main` 时归档到对应版本标题下。

规则数据的任何改动都会改变 `rulesetHash`，旧存档与回放会被拒绝加载——这是有意的设计。
改数据后必须运行 `python tools/validate_data.py --write-manifest` 更新清单，并在此记一笔。

## [Unreleased]

> 版本号从 M4 起随里程碑递增（`nexus/__init__.py` 的 `__version__` 现为 `0.4.0`）。M0–M3 从未赋予过版本号，
> 它们的变更一直累积在这里，原样保留；存档与回放能不能通用看 `schema_version` 与 `rulesetHash`，不看这个版本号。

### 2026-12-13 · 网页版：`python serve.py`，浏览器里玩同一套引擎

新增一条与桌面版并列的入口：`python serve.py`（默认 `http://127.0.0.1:30100/`，`--host/--port/--ai-delay/--seed` 可调）。
**规则数据、规则引擎、命令与投影一概没动**，`rulesetHash` 不变；网页版是纯增量：

- `nexus/web/`：`server.py`（只用标准库的 ThreadingHTTPServer）、`session.py`（包着 `MatchController` 的会话，
  后台线程替页面驱动 AI、播报与交接——只有"暗牌向本人揭示"会停下来等页面点"知道了"）、`assets.py`
  （按图鉴白名单把素材仓的 `pkm/<id>.gif` 与 `icon.zip` 原图递给浏览器解码，服务器不引入图像库）、
  `static/`（页面、样式、脚本，无框架无外部依赖）。工程根新增 `serve.py` 入口。
- 页面对命令只有一种发言权：`/api/state` 给一份带编号的合法命令表（目标格、路径、作用范围、按钮与气泡文字
  全部由桌面版同一套非 Qt 层算好），页面提交编号；编号带 revision，局面一变旧编号作废。前端构造不出命令，
  也就提交不出不合法的命令。`nexus/web/` 的模块一个都不 import Qt（有测试钉住）。
- 模式：人机（选执蓝/执红）、热座（同一页面出交接遮罩，两台设备各开一个浏览器也行）、观战（AI 对 AI）。
  保存 / 回放 / 情报手册仍在桌面版；对局结束网页版给一句话结论、双方阵容表与全知棋盘。
- 展示文字下沉：`skill_line`、`MOVEMENT_NAMES` 从 Qt 面板挪进 `view_model`（桌面行为不变，网页同源）。
- 测试：`tests.acceptance.test_web_ui`（8 条）：HTTP 上走完一整局人机对局直到结算；热座下另一位的手牌名
  不出现在我的状态里（同名卡我也有一张的不算，与桌面保密核对同一规则）；过期 / 出界编号被拒且不改状态；
  `/api/leave` 退回 `IDLE`；中文名字表与 `[hidden]` 防黑屏样式；静态文件与图路由（`..` 进不来）；
  服务器模块不含 Qt。设计见 `docs/design/08_WEB_UI.md`。
- 2026-12-13 真实浏览器修复：补上 `[hidden] { display: none !important; }`（修复 `.overlay` 盖住主菜单的黑屏），
  接入服务端中文名字表、裂隙候选与弃牌名、`/api/leave` 新对局入口、换视图清状态、悬停路径与预览、动图沿用，
  并过完 headless Chromium 全流程走查。

### 2026-12-12 · 界面重构：按《战棋 UI 重构方案》改排三个屏与棋盘视觉

参照 `~/poke/PokeNexus_UI/UI优化方案.md`（P0 基础布局、P1 选秀 + 部署、P2 对战交互、§5 棋盘视觉体系）。
**规则数据、规则引擎、命令与投影一概没动**：合法目标、费用、预览仍全部来自 `options` 与投影；`rulesetHash` 不变，
存档与回放不受影响。改动全部在界面层（`nexus/presentation/`）与两条测试断言（见下）。

- **全局主题**（`theme.py`）：色板换成方案的令牌（背景 `#101923`、面板 `#192634`、悬浮 `#243548`、阵营
  `#62c6ff` / `#ff8585`、行动金 `#e9c46a`、成功绿 `#72d6a0`）；按钮圆角 8、主要按钮更高、列表项圆角、深色
  工具提示、细滚动条。地形底色整体调成低饱和的"地图"色，纹理集中在中下部，中心留给棋子与标记。
- **棋盘视觉语法**（`board_view.py`、`tile_painter.py`、`unit_sprite.py`）：操作标记不再用半透明色块——
  合法移动 / 探索 / 部署是四角角框（青 / 金 / 蓝），攻击范围与目标是珊瑚色描边，悬停是细白描边，路径带箭头；
  暗格按情报等级加角框（L1 线索金色、L2 / L3 已识别青色），问号缩小一号；被控制的遗迹 / 核心加"蓝 / 红"小字；
  选中的单位是阵营色外环加白色四角。
- **选秀**（`draft_screen.py`）：左右各六个阵容槽（己方含自己选到的暗牌名；对方已选的暗牌只有"暗牌"与公开
  定位），中央候选池不变；顺序条改为已完成的收暗、当前实心加白描边、未来的只有描边；"就选这张"固定在底部。
  窗口窄于 1420 时两侧阵容收起。屏幕下方与两侧的已选记录文字保留（两条测试读它们）。
- **部署**（`deploy_screen.py`）：左侧三步框（进行中金色、已完成绿色），右侧名单按 初始 / 潜伏 / 待系统分配
  分组（区域与失散只写"由系统随机分配（不预览坐标）"）；棋盘不再罩一整片暗色——合法部署格蓝色角标、
  选定起点金色描边、待放潜伏位绿色角标（伏）。`BoardView.set_dimmed` 保留，部署屏不再使用。
- **对局**（`battle_screen.py` 及面板）：改为方案的三个列——左栏 `RosterPanel`（新增 `panels/roster_panel.py`）：
  己方六只伙伴的名单（状态 / 位置 / HP，点击一行 = 选中它），底部是移过来的 `VictoryPanel`；右栏操作台：
  单位面板（HP 改为真实血条 + 数值）、行动栏、"结束轮次"与固定的上下文区（提示 + 跳过动画 / 保存 / 导出回放 /
  做出选择 / 全图调试）——右栏不再整体滚动；底部一排是横排卡片的手牌（名字 / AP · 种类，悬停看说明）与战报。
  顶栏给双方 AP 加了分段条（每轮预算取规则集公开档位）。窄窗口或展开情报手册放不下棋盘时左栏整体收起
  （`_refit_roster`），棋盘面积优先。
- **两条测试断言随布局语义更新**（`tests/acceptance/test_ui_screens.py`）：部署屏不再调暗整片棋盘
  （断言 `dimmed == set()`），选定起点的高亮从 `target` 改为新的 `start`。其余 3,100 余行界面测试
  （控件名、文字、保密核对、三尺寸布局、120 DPI 子进程检查）原样通过——这是这次重构的硬约束。

### 2026-12-07 · 历史重写：旧素材管线的产物从全部历史里拿掉

**不是代码改动，是提交历史变了：`develop` 上的 6 个提交和 `feat/host-seams` 上的 2 个，除了最早的那一个，提交号全变；每个提交的内容是原来的内容减去三样东西。**
拿掉的是 M0 起入库的旧素材管线的产物：`assets/sprites/`（31 张条带图，从素材仓的动图抽出来的）、`assets/icons/`（31 张小图标，
从素材仓的 `icon.zip` 里出来的）、`assets/manifest.json`（它们的清单）——都是素材仓 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)
里已有东西的复制品。本工程自己的 20 张图（`assets/fx/`、`assets/ui/`）没有动；`tools/build_assets.py` 在旧提交里照旧。
一个普通的克隆从 3.07 MiB 降到 1.09 MiB。

- **怎么做的**：git-filter-repo 2.47.0，在一个只装着远端两个分支的克隆上
  `--invert-paths --path assets/sprites --path assets/icons --path assets/manifest.json`；一条 `--atomic` 的推送把两个分支一起
  换掉，各带一个旧值的租约（23:04）。推送之前逐个提交核对过：保留下来的每一个提交，树等于原来的树减去这三条路径，
  父提交一一对应，作者、提交人、日期和提交说明不变（提交说明和文件里原来就没有引用提交号的地方）；那三条路径下的
  65 个对象一个不剩。没有提交变空：8 个还是 8 个。
- **没有变的**：`feat/host-seams` 末梢的树和重写前是同一个（树的编号相同）；规则数据、`rulesetHash`、存档和回放与这件事无关。
- **对照表**（最早的那个提交在图片之前，号不变）：

  | 旧 | 新 | 日期 | 提交 |
  |---|---|---|---|
  | `2e5ac91` | `2e5ac91` | 2026-11-28 | docs: 设计文档集与开发计划 |
  | `408f5b6` | `af57898` | 2026-11-28 | M0 地基：工程骨架、PCG32、规则数据与校验、素材管线 |
  | `9189e79` | `10e80fc` | 2026-11-28 | M1 核心与建局：状态模型、选秀、部署、地图布局、校验、移动、视野情报、探索 |
  | `3c85379` | `db12041` | 2026-11-28 | M2 战斗：强袭与技能、伤害与异常、反击拦截警戒、场地天气连锁、延迟技能、事件渲染 |
  | `32f8425` | `ea791d2` | 2026-11-29 | M3 系统闭环：卡牌、成长、18 个强化、融合、控制、胜利、紧急唤醒、完整轮流程 |
  | `ddf2e3d` | `d86cda6` | 2026-11-29 | M4 可玩：PyQt5 界面、热座交接、规则 AI、存档与回放 |
  | `757ff69` | `3fa4bb0` | 2026-12-07 | 素材改为运行时读取；可以被 Pokemon_Battle_Env 的大厅接住 |
  | `29d48ce` | `d4e298d` | 2026-12-07 | README 和更新日志：素材仓的子模块钉在哪个提交上说准确 |

- **重写之前克隆的仓库**会看到自己的分支和远端对不上：重新克隆最省事；要留着，在工程根目录执行 `git fetch origin`
  和 `git reset --hard origin/<分支>`（工作区里会少掉那 63 个文件，它们在素材仓里）。**不要把旧历史上的分支推回来或合并
  回来**：一次就把旧历史整段带回来。
- **GitHub 那边**：克隆不再下载那些图，但仓库的占用不会马上降——PR 的 ref 牵着旧提交
  （Pokemon_Battle_Env 那一次也是这样，记在它的 `docs/plans/HISTORY_REWRITE_20261207.md`）。

### 2026-12-07 · 素材改为运行时读取；可以被 Pokemon_Battle_Env 的大厅接住

规则数据、规则引擎、规则 AI 都没有动：`rulesetHash` 仍是 `6ea6d725…`，0.4.0 的存档和回放照常读得出，
`tools/random_smoke.py` 和 `tools/ai_batch.py` 跑出来的数字和 `TEST_REPORT.md` 第 1 节的逐一相同。动的是素材从哪来、
怎么读，以及主窗口被别的程序接住时要的几处口子。

- **两种运行方式。** 自己作为一个仓库运行还是 `python run.py`（默认窗口、最小 1180×700、主菜单最后一颗是"退出"，
  都和以前一样）。另外可以被别的程序接住——现在是 Pokemon_Battle_Env 的大厅，它把本仓库挂在 `games/pokenexus`，
  在导航里给一行、主区域里给一页：`MainWindow(registry, data_root=…, embedded=True, assets=…)`。此时
  - 不碰 `QApplication`：样式表和调色板只设在这个窗口上，宿主自己的控件照旧；
  - 素材仓的目录、运行期目录（存档、回放、设置都在它之下）由宿主给；单指的 `save_dir` / `replay_dir` 更优先；
  - 主菜单最后一颗是"返回大厅"（`MainMenuScreen.set_leave_text`），点了只发 `leave` 信号，回不回、回到哪由宿主定；
  - 最小窗口是 1130×700（`EMBEDDED_MINIMUM`；大厅 1440×900 的那一页放得下）；
  - 宿主关闭时调 `shutdown()`：对局还没结束就先存一份，不弹框（独立运行时关窗口仍然是问一句，`closeEvent`）。
  本仓库不 import 宿主，`tests/test_isolation.py` 多一条守着这件事；被接住时要满足的事在 `tests/test_host.py`（16 个）。
- **宝可梦的图不再复制进仓库，运行时直接从素材仓读。** 棋子的动图（`pkm/<species>.gif`）用 `QImageReader` 逐帧读出、
  在内存里拼成条带图；小图标从素材仓的 `icon.zip` 里读。素材仓 [`PBE_assets`](https://github.com/Rinascere0/PBE_assets)
  现在是本仓库的子模块（`resource/assets`，钉在 `da19f99e`——2026-12-07 时 Pokemon_Battle_Env 钉着的那个提交，之后两边的指针各自往前走）：
  `git submodule update --init resource/assets`。找它的顺序（`assets.find_assets`）：宿主给的目录、环境变量 `PBE_ASSETS`
  （或 `run.py --assets DIR`；指错了不另找）、再从本工程根目录往上找 `resource/assets/pkm`（最多三层）。
  没有素材仓时棋子和图标没有图，界面照常起来，启动时在终端里说怎么取。
  本工程自己的 20 张图（`assets/fx/` 下 18 张属性图、`assets/ui/bg.png`、`assets/ui/app_icon.png`）留在原处。
  - 去掉的：`tools/build_assets.py`、`assets/sprites/`（31 张条带图）、`assets/icons/`（31 张）、`assets/manifest.json`，
    以及 `requirements.txt` 里的 `Pillow==9.5.0` 和 `pyinstaller==5.13.0`（前者只给那个脚本用，后者 M5 打包才要）。
    后三样（图片和清单）同一天晚上也从全部历史里拿掉了，见上面"历史重写"那一节。
  - **和以前不同的一处（有意的）**：棋子的每一帧是 Qt 解码出来的，不是 Pillow 9.5 抽出来的。旧条带图里有残影——
    31 个形态里 18 个、1541 帧里 324 帧，在今天的解码器（Pillow 13、Qt）给出透明的地方留着不透明的像素。
    `tests/test_assets.py` 把"取出来的每一帧就是 `QImageReader` 读出来的那一帧"钉住了。
  - `AssetStore` 的构造从 `AssetStore(folder)` 变成 `AssetStore(shared=None, own=OWN)`，`path()` 去掉了；
    `available` 现在说的是素材仓在不在。
- **运行期目录归在一处**（`nexus/app/paths.py` 的 `Dirs`）：独立运行时的默认还是工程根目录下的 `saves/`、`replays/`
  和 `saves/settings.json`；被接住时是宿主给的目录。`Settings` 记得自己是哪个文件读来的（`path`），
  `save()` 不带参数就写回那一个。
- **`tools/lint_source.py` 和 `tests/ui_secrecy.py` 认字符串字面量的写法**：3.8 起 `ast.Str` 是弃用警告（3.12 上全套测试
  带 `-W default` 会报），换成 `ast.Constant`；3.7 的解析器给的还是 `ast.Str`，所以两样都认
  （`lint_source.string_literal`）。只认其中一种的话，在 3.7 上检查器会把每个模块的文档字符串当成 import 之前的代码。
- **测试**：477 → 506 个用例，38 → 39 个模块。`tests/test_assets.py` 8 → 18（不依赖素材仓的那几组在任何检出里都跑，
  读真素材仓的那一组没检出时跳过并写明原因）；新的 `tests/test_host.py` 16 个；`tests/test_isolation.py` 7 → 8；
  `tests/test_source_hygiene.py` 10 → 11；`tests/acceptance/test_ui.py` 12 → 13。数字和这台机器上的两个例外见
  `TEST_REPORT.md` 第 7 节。
- **文档**：`README.md`（素材、两种运行方式）、`docs/design/06_UI_DESIGN.md` 第 7 节重写，`00_OVERVIEW.md` 第 2、3 节、
  `01_ARCHITECTURE.md` 的目录、`docs/PROGRESS.md`、`docs/DEVELOPMENT_PLAN.md` 跟着改。

### M4 · 可玩（2026-11-29，版本 0.4.0）

界面、热座交接、规则 AI、存档与回放。第一次有"对局之外"的东西：

- **界面**（`nexus/presentation/`，PyQt5）：主菜单、新对局对话框、选秀屏、部署屏、交接遮罩、对局屏（棋盘、顶栏、
  胜利进度、单位面板、行动栏、手牌、日志、可以展开的情报手册）、强化 / 裂隙 / 各类选择的对话框、确认气泡、
  结算屏、回放屏、设置与开发菜单。其中不依赖 Qt 的六个模块（界面模型、选目标、各类文字表、设置）可以单独取走。
- **规则 AI**（`nexus/ai/`）：只凭该玩家自己的投影、公开定义与引擎给出的合法命令做决定；权重在 `nexus/ai/ai_weights.json`。
- **对局控制器、存档、回放**（`nexus/app/`）：`MatchController` 决定"现在谁是观看者、给谁看什么"，热座换人必经交接；
  存档原子写、加载校验；回放从头重放并逐步比对哈希，全知回放只对已结束的对局开放。
- **对局选项**：建局时可以设定双方的"自动拦截"开关（规则书第 8 节的玩家规则设置），它参与状态哈希，
  随存档与回放一起保存（`RulesEngine.new_game(registry, seed, options)`）。
- **开发工具**：`tools/ai_batch.py`（无界面批量对局 → CSV）、`tools/replay_cli.py`（命令行校验回放 / 存档）、
  `tools/ui_snapshot.py`（界面截图）；`tools/lint_source.py` 新增几类残留的检查。

### 变更（规则数据）

- M4：`cards.json` 的 11 张卡、`fusions.json` 的 6 个链接各新增 `desc`——给玩家看的效果说明（取自规则书 §6、§7、§9），
  仅显示、不参与逻辑；卡牌与链接的 `desc` 现为必填（空白也拒绝加载）。数值与 ID 都没有变。
  **`rulesetHash` 随之变化**（`907ac879…` → `6ea6d725…`）；M4 之前没有存档或回放，所以没有东西依赖旧值。
- `augments.json`：18 个强化各新增 `desc`——给玩家看的说明文字（强化三选一界面显示用），仅显示、不参与逻辑。
  强化 ID、分池、指定单位数、数值都没有变。**`rulesetHash` 仍然随之变化**（`1f43e4cb…` → `907ac879…`），
  因为它覆盖全部数据文件；目前还没有存档或回放依赖旧值。
- `skills.json` · `splash`（跃起）、`agility`（高速移动）：效果补上 `"on": "self"`。
  - 原因：数据不完整。`move_bonus` 效果漏写作用对象，结算流水线会跳过它，这两个技能此前完全不生效。
  - 同时新增数据校验：除 `scout`、`delayed_damage` 外，任何效果漏写 `on` 都在加载时报错。
- `ruleset.json` · `field`：`smoke: "round_end"` 改名为 `smoke_bomb: "round_end"`，数值不变。
  - 原因：数据录入错误。规则书 §8 技能表写明"烟幕 / 隐匿：烟雾 **2 轮末**"，
    §7.2 写"局部场地默认持续 2 次轮末，**烟雾弹**除外"。原先的实现让所有烟雾都只到本轮末，
    使两个技能的持续时间比规则书少一轮。
  - 现在的取值：技能产生的场地（含烟雾）一律取 `field.duration`（2）；
    只有烟雾弹卡牌产生的烟雾取 `field.smoke_bomb`（到本轮末）。

### 变更（引擎行为）

- 新增可实现的行为（M2 战斗）：`BASIC_ATTACK`、`SKILL`，以及伤害、异常、护盾、守住、反击、
  拦截、警戒、推动、天气与局部场地、元素连锁、延迟技能（预知未来）的结算。
  此前这两个行动种类返回 `NOT_IMPLEMENTED`。
- 事件渲染：战斗相关事件按设计 04A §6 的可见性表分发给行动者与对方（见 `nexus/core/engine/render_*.py`）。
- 攻击拆掉陷阱或打空格子后，对方现在会收到"该格已清理"的 `tile_cleared` 事件（只含格与清理状态，不含内容）。
- 玩家投影新增：`world.delayed`（与观看者有关的预知未来记录）；
  当前可见的敌方单位新增 `statuses`（规则书 §5.2"可见其受伤与异常"）。
- 修复：`MOVE_EXPLORE` 的路径本身踏过目标格时，随后的探索因格内已无内容而抛 `RULE_EXCEPTION`；
  现在无事发生并给出说明事件。
- 修复：移动途中被警戒击倒时，`moved` 事件的终点为空导致渲染崩溃。
- 修复：一般属性的技能在玩家投影与 `attack_launched` / `damage` 事件里被写成 `element: null`。
  原因是 `ElementType.NORMAL` 的枚举值是 0，显示用的三处判断误用了真值判断（应为 `is not None`）。
  伤害结算不受影响（那里一直用的是显式比较）。

### 开发工具

- `tools/lint_source.py`：源码卫生检查（未使用的导入、文件尾残留、对 `ElementType.NORMAL` 的真值判断等），
  并由 `tests/test_source_hygiene.py` 断言仓库干净
- `tools/random_smoke.py`：随机走完若干整局并逐事件检查可见性（泄露检查与测试共用同一份实现）。
  M3 起可选第三个参数指定策略：`uniform`（默认，纯随机）、`greedy`（"进取"：偏好宣言、占领遗迹、
  瞄准敌人的攻击、走向未占领的遗迹）、`both`；汇总行新增"结束方式"的统计。
  原因：纯随机对局几乎总是走到第 12 轮评分，"宣言 → 维持 / 取消 → 仪式"这条路径在一次冒烟里从不出现
- 清掉 37 个未使用的导入与两处 M1 遗留的文件尾 `__all__`，行为不变

### M3 · 系统闭环（引擎行为）

- 新增可实现的行为：`PLAY_CARD`、`DISCARD_FOR_ENERGY`、`EVOLVE`、`UNEQUIP_EVIOLITE`、`SPECIALIZE`、`LEARN`、
  `LINK`、`CLAIM`、`DECLARE`、`EMERGENCY_WAKE`、`CHOOSE`，以及 11 种卡牌的效果、XP / RP 的全部来源、
  18 个强化、6 种融合链接、遗迹控制与共鸣积分、四条胜利路线、全灭、第 12 轮终局评分。
  **至此 24 种行动全部实现，不再有任何行动返回 `NOT_IMPLEMENTED`**（此前探索裂隙会返回它）。
- 新增两个阶段与一种行动：第 2 / 5 / 8 轮开始进入 `AUGMENT_CHOICE`（双方各秘密三选一）；
  裂隙强化与战斗惯性的免费移动进入 `PENDING_CHOICE`；两者都用 `CHOOSE` 提交（`route` = `augment` / `rift` / `momentum`）。
- **移除一项临时行为**：第 12 轮结束时若无人获胜，M1–M2 按 `DRAW` + `MAX_ROUNDS_UNSCORED` 结束；
  现在是正式的终局评分，`result.reason` 为 `FINAL_VP` / `FINAL_SURVIVORS` / `FINAL_HP` / `FINAL_DRAW` 之一，
  `result.vp` 给出双方的拆分。其它结束方式：`ANNIHILATION`、`MUTUAL_ANNIHILATION`、`RITUAL`、
  `RITUAL_<VP|SURVIVORS|HP|DRAW>`。
- 玩家投影：`augment` 区块从恒为空变为真实内容（自己的候选与选择、对手是否已选）；
  `opponent.link_id` 在对手的链接首次触发之后才给出类型。`pending`、`you` 里的强化 / 链接 / 宣言等字段
  此前只是占位，现在有真实取值。
- 事件：新增 `claim_failed`（共鸣因隐藏的相邻敌人而失败）。此前已定义但从不发出的事件类型现在都会发出
  （`ap_gained`、`augment_*`、`card_played` / `card_discarded`、`claim_set` / `claim_lost`、`cp_gained`、
  `declaration_*`、`emergency_awaken`、`eviolite_*`、`evolved`、`link_*`、`rift_opened`、`choice_required`、
  `skill_learned` / `skill_forgotten`、`specialized`）。
  删掉三个从未使用的常量 `ap_spent`、`ep_spent`、`damage_blocked`。
- 可见性：强化候选与选择、手牌内容、碎片、XP / RP、强化的种类与是否已触发都只给本人；对方只知道手牌数、
  强化数量、RP 的公开下界。天气卡公开卡名，其余卡牌只有目标单位对对方可见时才显示"使用了道具"。
  进化与装备辉石在单位可见时对对方公开。没有渲染规则的事件类型只给出类型名、不带任何字段。
- 轮始 / 轮末：轮末新增"重算控制 → 每座稳定遗迹 +1 CP → 全灭 / 到期仪式 / 第 12 轮评分"；
  护盾、警戒、移动加成、`exposed` 的清理由下一轮轮始承担（设计写在轮末；两者之间没有任何结算，效果相同）。
- 公开错误码：新增 22 个——`CARD_NOT_IN_HAND`、`USE_EVOLVE`、`USE_LEARN`、`NOT_ENOUGH_XP`、`NOT_ENOUGH_FRAGMENTS`、
  `EVIOLITE_EQUIPPED`、`EVIOLITE_JUST_REMOVED`、`NOT_EQUIPPED`、`ALREADY_SPECIALIZED`、`ALREADY_KNOWN`、
  `SKILL_SLOTS_FULL`、`EXCLUSIVE_SKILL`、`NO_DAMAGE_SKILL`、`ILLEGAL_POSITION`、`WRONG_CHOICE`、`ILLEGAL_CHOICE`、
  `LINK_REQUIREMENTS`、`ALREADY_USED`、`WRONG_ROUND`、`ALREADY_DECLARED`、`DECLARE_NOT_READY`、`RELIC_CONTESTED`。
  既有的错误码没有一个被改名或删除。完整列表见 `docs/design/01_ARCHITECTURE.md` 第 8 节。

### M4 · 可玩（引擎行为）

规则本身没有变。为了给界面、AI、存档与回放提供入口，引擎门面与投影有下面这些变化：

- 新增 `RulesEngine.command_options(player)`（`legal_options`）：合法命令连同引擎算好的最终费用（`CommandOption`）。
  界面列按钮、AI 打分都只用它，不自己再算费用；`legal_commands` 现在由它导出。
- 新增 `RulesEngine.spectator_view()`（全知视图，`engine/spectator.py`）：只在对局结束后提供，未结束时抛错。
  它不是 `PlayerView`，不能发给任何一侧的玩家或 AI。
- 新增 `engine/forecast.py`：已知信息下的预览——技能覆盖哪些格、对已知目标的伤害范围。只读投影，不接触真值。
- 历史里每条记录的哈希现在在**切换行动者之后**计算。此前在切换之前算：两份只差"轮到谁"的状态有同一个哈希，
  回放与存档的哈希校验发现不了"行动者错了"。`state_hash()` 本身的算法与取值没有变。
- 修复：`result.route` 用真值判断枚举，路线"王牌觉醒"（枚举值为 0）在投影里被写成 `null`。
- 修复：`GUARD`（警戒）多发一条 `action_started(action="guard")` 事件；引擎统一发出的"X：警戒"事件保留。
- 事件文字里的属性名由英文键改为中文（`fire/flying` → `火/飞行`）：侦察到的单位、探索到的敌方休眠单位、
  可见敌人的标签。渲染规则（谁看得见哪条事件）没有变。
- 玩家投影里的手牌（`you.hand[*]`）新增 `desc`（卡牌数据里的效果说明）。

### 裁定补充

见 `docs/design/05_RULINGS.md`：R-23–R-34 来自 M2，R-35–R-54 来自 M3。
