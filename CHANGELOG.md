# 变更记录

本文件记录**规则数据**（`nexus/core/data/json/`）与对外行为的变更。采用"未发布"累积的方式，
每个里程碑合并进 `main` 时归档到对应版本标题下。

规则数据的任何改动都会改变 `rulesetHash`，旧存档与回放会被拒绝加载——这是有意的设计。
改数据后必须运行 `python tools/validate_data.py --write-manifest` 更新清单，并在此记一笔。

## [Unreleased]

> 版本号从 M4 起随里程碑递增（`nexus/__init__.py` 的 `__version__` 现为 `0.4.0`）。M0–M3 从未赋予过版本号，
> 它们的变更一直累积在这里，原样保留；存档与回放能不能通用看 `schema_version` 与 `rulesetHash`，不看这个版本号。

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
