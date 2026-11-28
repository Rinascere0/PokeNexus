# 变更记录

本文件记录**规则数据**（`nexus/core/data/json/`）与对外行为的变更。采用"未发布"累积的方式，
每个里程碑合并进 `main` 时归档到对应版本标题下。

规则数据的任何改动都会改变 `rulesetHash`，旧存档与回放会被拒绝加载——这是有意的设计。
改数据后必须运行 `python tools/validate_data.py --write-manifest` 更新清单，并在此记一笔。

## [Unreleased]

### 变更（规则数据）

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
- `tools/random_smoke.py`：随机走完若干整局并逐事件检查可见性（泄露检查与测试共用同一份实现）
- 清掉 37 个未使用的导入与两处 M1 遗留的文件尾 `__all__`，行为不变

### 裁定补充

见 `docs/design/05_RULINGS.md`（R-23 起）。
