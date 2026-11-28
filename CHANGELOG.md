# 变更记录

本文件记录**规则数据**（`nexus/core/data/json/`）与对外行为的变更。采用"未发布"累积的方式，
每个里程碑合并进 `main` 时归档到对应版本标题下。

规则数据的任何改动都会改变 `rulesetHash`，旧存档与回放会被拒绝加载——这是有意的设计。
改数据后必须运行 `python tools/validate_data.py --write-manifest` 更新清单，并在此记一笔。

## [Unreleased]

### 变更（规则数据）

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

### 裁定补充

见 `docs/design/05_RULINGS.md`：R-23–R-34 来自 M2，R-35–R-54 来自 M3。
