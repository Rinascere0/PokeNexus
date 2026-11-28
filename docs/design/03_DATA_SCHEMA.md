# 03 · 数据定义与配置契约

全部内容录入 `nexus/core/data/json/`。ID 用稳定 `snake_case`；`name` 仅显示。数值逐行来自规则书第 5–9 节，**不得**从正作推断。

## 1. 文件一览

| 文件 | 内容 | 校验要点 |
|---|---|---|
| `type_chart.json` | 14 个用到的攻击属性 → 克制 / 抵抗 / 免疫 | 引用合法；双向可查 |
| `species.json` | 31 个形态（12 基础 + 19 进化），进化边内嵌 | ID 唯一；进化无环；技能可解析；`stage` 与图一致 |
| `skills.json` | 42 个技能 | 元素在属性表内；效果 op 全部已注册 |
| `cards.json` | 11 种卡 + 地图道具清单 | 总数 40；地图道具 8 且与规则一致 |
| `augments.json` | 18 个强化 | 每池 ≥3；handler 已注册 |
| `fusions.json` | 6 个链接 | 标签引用合法 |
| `ruleset.json` | 全部可调数值 | 键完整、非负 |
| `map_standard.json` | 固定地图地形 | 81 格；遗迹 3、核心 2 |
| `manifest.json` | 文件名 + SHA256 列表 | 合成 `rulesetHash` |

`rulesetHash = sha256(按文件名排序拼接各文件 SHA256)`。加载时逐项校验，任一失败抛 `DataError`（启动即暴露，不允许带病运行）。

## 2. 宝可梦（`species.json`）

| id | 名称 | 属性 | 定位 | HP/ATK/ARM/MOV | 移动 | 初始技能 | 进化（XP；数值；新技能） |
|---|---|---|---|---|---|---|---|
| `pikachu` | 皮卡丘 | 电 | 速度 | 6/2/0/3 | 陆 | 电击、电光一闪 | →雷丘（2；ATK+1；十万伏特） |
| `charmander` | 小火龙 | 火 | 攻击 | 7/2/0/2 | 陆 | 火花、烟幕 | →火恐龙（2；ATK+1；翅膀攻击）→喷火龙（3；ATK+1；火/飞、飞行；空气斩） |
| `squirtle` | 杰尼龟 | 水 | 防御 | 9/1/1/2 | 水行 | 水枪、缩入壳中 | →卡咪龟（2；ARM+1；水之波动）→水箭龟（3；ARM+1；水炮） |
| `bulbasaur` | 妙蛙种子 | 草/毒 | 均衡 | 8/1/1/2 | 陆 | 藤鞭、寄生种子 | →妙蛙草（2；ARM+1；光合作用）→妙蛙花（3；ATK+1；飞叶风暴） |
| `pidgey` | 波波 | 一般/飞 | 速度 | 6/1/0/3 | 飞 | 起风、搜索 | →比比鸟（2；ATK+1；翅膀攻击）→大比鸟（3；ATK+1；空气斩） |
| `snorlax` | 卡比兽 | 一般 | 防御 | 12/2/1/1 | 陆 | 重压、睡觉 | 无 |
| `gastly` | 鬼斯 | 幽灵/毒 | 技巧 | 6/2/0/2 | 穿墙 | 舌舔、隐匿 | →鬼斯通（2；ATK+1；暗影球）→耿鬼（3；ATK+1；祸不单行） |
| `riolu` | 利欧路 | 格斗 | 攻击 | 7/2/0/2 | 陆 | 波导弹、看穿 | →路卡利欧（2；ATK+1；格斗/钢；近身战） |
| `magikarp` | 鲤鱼王 | 水 | 均衡 | 5/1/0/2 | 水行 | 撞击、跃起 | →暴鲤龙（2；ATK+1；水/飞、飞行；咬碎） |
| `ralts` | 拉鲁拉丝 | 超能 | 支援 | 6/1/0/2 | 陆 | 念力、治愈波动 | →奇鲁莉安（2；ATK+1；精神强念）→沙奈朵（3；ATK+1；预知未来） |
| `eevee` | 伊布 | 一般 | 均衡 | 7/1/0/2 | 陆 | 撞击、帮助 | →火伊布（2；ATK+1；火；喷射火焰）／水伊布（2；ARM+1、水行；水；水之波动）／雷伊布（2；ATK+1、MOV+1；电；十万伏特） |
| `onix` | 大岩蛇 | 岩/地 | 防御 | 10/1/2/2 | 陆 | 岩崩、束缚 | →大钢蛇（2；ARM+1；钢/地；铁尾） |
| `raichu` `charmeleon` `charizard` `wartortle` `blastoise` `ivysaur` `venusaur` `pidgeotto` `pidgeot` `haunter` `gengar` `lucario` `gyarados` `kirlia` `gardevoir` `flareon` `vaporeon` `jolteon` `steelix` | 对应进化形态 | 面板 = 基础 + 累积加成，HP 每阶段 +2 | 无再进化者 `evolutions=[]` |

**说明**：规则书"每次额外HP+2"指每次进化最大 HP 与当前 HP 各 +2。两段进化的形态 HP 为 基础+2（一段）、基础+4（两段）。选秀池顺序固定为上表前 12 行的顺序（生成 12 个槽位后洗牌）。

```json
{"id":"pikachu","name":"皮卡丘","base":true,"stage":0,
 "types":["electric"],"role":"speed","movement":"land",
 "stats":{"hp":6,"atk":2,"arm":0,"mov":3},
 "skills":["thunder_shock","quick_attack"],
 "evolutions":[{"to":"raichu","xp_cost":2,"fragment_cost":2,"stat_delta":{"atk":1},
                "type_override":null,"movement_override":null,"new_skill":"thunderbolt"}]}
```

## 3. 技能（`skills.json`）

格式：AP/EP，形状，威力，效果。未注明伤害属性者（烟幕、搜索、缩入壳中、寄生种子、睡觉、隐匿、看穿、跃起、帮助、守住、高速移动、光合作用、治愈波动）为无属性非伤害技能。

| id | 名称 | AP/EP | 形状 | 威力 | 效果 |
|---|---|---|---|---|---|
| `thunder_shock` | 电击（电） | 2/1 | 直线3 投射 | +1 | 感电（需造成正伤害） |
| `quick_attack` | 电光一闪（一般） | 1/1 | 近战 | −1 | 不触发反击 |
| `ember` | 火花（火） | 2/1 | 直线2 投射 | +1 | 灼烧（需正伤害） |
| `smokescreen` | 烟幕 | 1/1 | 自身 | — | 烟雾至本轮末 |
| `water_gun` | 水枪（水） | 2/1 | 直线3 投射 | +1 | 命中格潮湿、清火 |
| `withdraw` | 缩入壳中 | 1/1 | 自身 | — | 护盾2 |
| `vine_whip` | 藤鞭（草） | 2/1 | 直线2 投射 | +1 | 束缚（需正伤害） |
| `leech_seed` | 寄生种子 | 2/1 | 距离2 已揭示敌人 | — | 寄生 |
| `gust` | 起风（飞） | 2/1 | 直线3 投射 | +1 | 目标沿射线推1格 |
| `search` | 搜索 | 1/1 | 自身距离2 | — | 至多2格各侦察一级 |
| `slam` | 重压（一般） | 2/1 | 周围1 | +1 | 虚弱（需正伤害） |
| `rest` | 睡觉 | 1/1 | 自身 | — | 回复3 HP，睡眠 |
| `lick` | 舌舔（幽灵） | 2/1 | 近战 | +1 | 感电（需正伤害） |
| `conceal` | 隐匿 | 1/1 | 自身 | — | 烟雾至本轮末 |
| `aura_sphere` | 波导弹（格斗） | 2/1 | 直线3 投射 | +1 | — |
| `detect` | 看穿 | 1/1 | 自身 | — | 守住 |
| `tackle` | 撞击（一般） | 2/0 | 近战 | 0 | — |
| `splash` | 跃起 | 1/0 | 自身 | — | 下次移动 MOV+1（本轮） |
| `confusion` | 念力（超能） | 2/1 | 直线3 投射 | +1 | — |
| `heal_pulse` | 治愈波动 | 2/1 | 距离2 友军 | — | 回复3 HP |
| `help` | 帮助 | 1/1 | 距离2 其他友军 | — | 恢复1 EP |
| `rock_slide` | 岩崩（岩） | 2/1 | 距离2 单格抛射 | +1 | 可选未知格 |
| `bind` | 束缚（一般） | 2/1 | 近战 | 0 | 束缚 |
| `protect` | 守住 | 1/1 | 自身 | — | 守住 |
| `energy_ball` | 能量球（草） | 2/1 | 直线3 投射 | +1 | — |
| `agility` | 高速移动 | 1/1 | 自身 | — | 下次移动 MOV+2（本轮） |
| `thunderbolt` | 十万伏特（电） | 3/2 | 直线4 贯穿 | +2 | 感电（需正伤害） |
| `flamethrower` | 喷射火焰（火） | 3/2 | 直线3 贯穿 | +2 | 灼烧（需正伤害）；末端格火焰 |
| `heat_wave` | 热风（火） | 3/2 | 周围2 | +1 | 灼烧（需正伤害） |
| `water_pulse` | 水之波动（水） | 2/1 | 直线3 投射 | +1 | 推1格、潮湿 |
| `hydro_pump` | 水炮（水） | 3/2 | 直线4 贯穿 | +2 | 潮湿 |
| `synthesis` | 光合作用 | 2/1 | 自身 | — | 回复4 HP |
| `leaf_storm` | 飞叶风暴（草） | 3/2 | 周围2 | +1 | 束缚（需正伤害） |
| `wing_attack` | 翅膀攻击（飞） | 2/1 | 近战 | +2 | — |
| `air_slash` | 空气斩（飞） | 3/2 | 直线4 投射 | +2 | 推1格 |
| `shadow_ball` | 暗影球（幽灵） | 2/1 | 直线3 投射 | +2 | — |
| `hex` | 祸不单行（幽灵） | 3/2 | 距离3 单体 | +1 | 目标带异常时 +2 |
| `close_combat` | 近身战（格斗） | 3/2 | 近战 | +3 | 自身虚弱 |
| `crunch` | 咬碎（一般） | 2/1 | 近战 | +2 | — |
| `psychic` | 精神强念（超能） | 2/1 | 距离3 单体 | +2 | 推1格 |
| `future_sight` | 预知未来（超能） | 4/3 | 全图锁定已揭示敌人 | +2 | 下一轮开始结算；目标离格则落空；不触发反击；计入伤害行动次数 |
| `iron_tail` | 铁尾（钢） | 3/2 | 近战 | +3 | — |

```json
{"id":"thunderbolt","name":"十万伏特","ap":3,"ep":2,"element":"electric",
 "target":{"shape":"line","range":4,"projectile":"piercing","allow_unknown":true},
 "effects":[
   {"op":"damage","power":2},
   {"op":"status","kind":"electrified","on":"hit","condition":"positive_hp_damage"}]}
```

**效果 op 全集**（由 `systems/combat_pipeline.py` 与 `combat_effects.py` 解释执行；未知 op 在数据校验时即报错）。
除 `scout`、`delayed_damage`（作用对象由 op 自己决定）外，每个效果都必须写明作用对象 `on`；
`damage`、`fixed_damage`、`push` 可以省略，加载时默认 `hit`。其余效果漏写 `on` 会在加载时报错——
漏写的效果在结算时会被静默跳过，这类缺陷 M2 期间真实出现过：

| op | 参数 | 说明 |
|---|---|---|
| `damage` | `power`、`bonus_if_target_statused` | 技能伤害，走伤害公式 |
| `fixed_damage` | `amount` | 固定伤害，无视护甲与属性，可被护盾吸收，不触发反击 |
| `heal` | `amount`、`on: self \| hit` | 回复，截断上限 |
| `restore_ep` | `amount`、`on: self \| hit` | 恢复 EP，截断上限 |
| `shield` | `amount`、`on` | 护盾，上限 3 |
| `status` | `kind`、`on`、`condition: always \| positive_hp_damage` | 异常，同名刷新时长；持续几次轮末取自 `ruleset.status` |
| `push` | `distance`、`mode: along_ray \| away_from_caster` | 推动，只能到相邻合法空格 |
| `field` | `kind`、`on: hit_tile \| self_tile \| ray_end` | 创建/替换局部场地；持续几次轮末取自 `ruleset.field` |
| `clear_field` | `kind`、`on` | 清除场地（标准数据未使用） |
| `scout` | `range`、`max_targets`、`levels` | 侦察（搜索技能：目标格由命令的 `payload.scout_tiles` 给出） |
| `move_bonus` | `amount`、`scope: next_move_this_round`、`on: self` | 移动加成 |
| `delayed_damage` | `delay_rounds`、`power` | 延迟结算（目标取自命中快照） |

`conditional` 之类的条件分支**不是**受支持的 op：数据里出现即校验失败。规则书里唯一的条件威力
（祸不单行"目标有异常时额外 +2"）用 `damage` 的 `bonus_if_target_statused` 表达。

技能标志位：`flags.no_counter`（电光一闪）。直线技能的 `target.allow_unknown` 恒为 `true`（可以指向未知格）；
岩崩用 `shape: target` + `filter: tile` 表达"距离 2 的任意格"。是否计入伤害行动次数由定义派生：
**"伤害技能"** = 含 `damage` 或 `delayed_damage` op 的技能（基础攻击不算）。

## 4. 卡牌（`cards.json`）

| id | 名称 | 数量 | AP | 目标 | 处理 |
|---|---|---:|---:|---|---|
| `potion` | 伤药 | 8 | 1 | 己方激活单位且未满血 | 回复 3 HP |
| `energy_drink` | 能量饮料 | 5 | 1 | 己方激活单位且 EP 未满 | 恢复 2 EP |
| `evolution_stone` | 进化石 | 6 | 2 | 满足 XP 条件的己方单位 | 走 `EVOLVE`，资源 = 本卡 |
| `eviolite` | 进化辉石 | 4 | 1 | 可继续进化的己方激活单位 | 装备辉石 |
| `smoke_bomb` | 烟雾弹 | 4 | 1 | 己方单位所在格 | 烟雾至本轮末 |
| `scanner` | 探测仪 | 4 | 1 | 己方激活单位 | 其相邻至多 2 个暗格各升一级 |
| `rain_dance` | 求雨 | 2 | 2 | 无 | 雨天 2 次轮末 |
| `sunny_day` | 大晴天 | 2 | 2 | 无 | 晴天 2 次轮末 |
| `tm_protect` | 学习机：守住 | 2 | 1 | 己方激活单位 | 学会 `protect` |
| `tm_energy_ball` | 学习机：能量球 | 2 | 1 | 同上 | 学会 `energy_ball` |
| `tm_agility` | 学习机：高速移动 | 1 | 1 | 同上 | 学会 `agility` |

合计 40。地图普通道具 8 件：`potion`×2、`energy_drink`×2、`evolution_stone`×1、`eviolite`×1、`smoke_bomb`×1、`scanner`×1，为独立卡实例，不从公共牌库扣除。普通消耗道具（资源回收生效范围）：`potion` `energy_drink` `smoke_bomb` `scanner`。

## 5. 强化（`augments.json`）

每个强化：`id` `name` `tier`（`normal` / `advanced` / `final`）`handler`（命名处理函数）`targeted: bool`（选择时需指定单位）。内容与触发点见 `04_RULES_ALGORITHMS_B.md` 第 7 节。

普通：`sixth_sense` 第六感 · `void_within` 空无之中 · `nimble_steps` 灵巧步伐 · `resource_recycle` 资源回收 · `grass_ambush` 草木皆兵 · `energy_reserve` 能量储备
高级：`first_strike` 先发制人 · `mutual_support` 共同进退 · `little_giant` 小小巨人 · `counter_balance` 攻守转换 · `weather_cycle` 天气循环 · `lone_monarch` 孤高王者
终局：`battle_momentum` 战斗惯性 · `omniscience` 全域感知 · `hold_ground` 坚守阵地 · `last_stand` 背水一战 · `energy_surge` 能量涌动 · `final_resonance` 最终共鸣

## 6. 融合链接（`fusions.json`）

| id | 名称 | 要求 | handler |
|---|---|---|---|
| `conductive_network` | 导电网络 | 电 + 水 | 电技能命中潮湿目标后，额外向相邻潮湿敌人传导 1 固定伤害（替代普通传导），施法者恢复 1 EP |
| `fire_wing` | 火翼 | 火 + 飞 | 火系伙伴首次火技能威力 +1 |
| `oasis` | 绿洲 | 草 + 水 | 水系伙伴施加潮湿时，该格改为草场 |
| `offense_defense` | 攻守相济 | 攻击定位 + 防御定位 | 防御伙伴拦截后，攻击伙伴恢复 1 EP |
| `mind_network` | 精神网络 | 支援 + 任意 | 支援伙伴首次治疗另一链接伙伴时额外回复 1 HP |
| `grow_together` | 共同成长 | 任意两只 | 其中一只首次取得 XP 时另一只 +1 XP |

"X + Y"指两只链接单位的属性/定位集合中分别出现 X 与 Y（任一单位满足其一即可，顺序无关）。

## 7. 规则集（`ruleset.json`，全部可调）

```json
{
  "ruleset_version": "2.1",
  "board_size": 9, "players": 2, "team_size": 6, "open_draft_slots": 6,
  "max_rounds": 12,
  "ap_schedule": [{"from_round": 1, "ap": 6}, {"from_round": 4, "ap": 7}, {"from_round": 8, "ap": 8}],
  "max_extra_ap_per_round": 2,
  "ep": {"initial": 2, "max": 3, "round_recovery": 1, "charge_amount": 2, "discard_convert_amount": 1},
  "fatigue": {"free_actions_per_round": 2, "extra_ap": 1},
  "damage_action_limit_per_round": 2, "max_free_actions_per_round": 1,
  "hand": {"limit": 6, "initial_draw": 3, "round_draw": 1},
  "event_cap": 256, "shield_cap": 3,
  "costs": {"move":1,"scout":1,"explore":1,"move_explore":2,"awaken":1,"basic_attack":2,
            "charge":1,"evolve":2,"unequip_eviolite":1,"specialize":2,"claim":1,"guard":1,
            "discard_for_energy":1,"link":2,"emergency_wake":2,"declare":1,"draw":1},
  "growth": {"stage_xp_cost": [2, 3], "stage_fragment_cost": [2, 3], "evolve_hp_delta": 2,
             "eviolite_hp_delta": 2, "specialize_xp": 2, "specialize_fragments": 2,
             "base_skill_slots": 3, "evolved_skill_slots": 4,
             "support_rp_threshold": 3},
  "rewards": {"find_partner_xp": 1, "find_partner_rp": 1, "resource_xp": 1,
              "ko_xp": 1, "ko_rp": 2, "first_evolve_rp": 1, "relic_xp": 1, "relic_rp": 1},
  "vision_range": 2, "scout_range": 1, "search_range": 2,
  "relic_tiles": [38, 40, 42], "core_tiles": [4, 76],
  "deploy": {"rows": {"0": [0, 1], "1": [7, 8]}, "ambush_max_distance": 2,
             "regional_rows": {"0": [0, 1, 2], "1": [6, 7, 8]}, "central_rows": [3, 5],
             "regional_near_distance": 3, "resource_near_distance": 3, "layout_retries": 100},
  "map": {"items_per_side": 4, "fragments_per_side": 3, "traps_per_side": 2,
          "voltorb_total": 3, "decoy_total": 1, "rifts_per_side": 1,
          "side_items_fixed": ["potion", "energy_drink"],
          "side_items_pool": ["evolution_stone", "eviolite", "smoke_bomb", "scanner"]},
  "augment_rounds": [2, 5, 8], "augment_candidates": 3,
  "link": {"start_round": 5, "range": 4, "max_triggers_per_round": 1},
  "declare": {"min_round": 1, "max_round": 11},
  "victory": {"ace": {"rp": 8, "kinds": 2}, "resonance": {"count": 4, "unit_rp": 3, "total_rp": 16},
              "hegemony": {"cp": 10, "relics": 2}, "suppression": {"kills": 4}},
  "vp": {"ko": 3, "relic": 2, "unit_rp3": 2, "partner_found": 1, "ace_bonus": 3, "enemy_core": 3},
  "status": {"burn": 2, "poison": 3, "electrified": 2, "bind": 1, "freeze": 1, "sleep": 1,
             "taunt": 1, "weaken": 2, "mark": 2, "leech": 2, "protect": 1},
  "weather": {"duration": 2}, "field": {"duration": 2, "smoke": "round_end"},
  "counter": {"power": -1, "ep": 1}, "intercept": {"ep": 1, "min_arm": 1},
  "voltorb_damage": 3, "emergency_wake": {"ap": 2, "per_game": 1},
  "ai": {"max_commands_per_round": 32}
}
```

## 8. 地图（`map_standard.json`）

```json
{"id":"standard","rows":[
 ". . G . K . G . .", ". H . G . G . H .", ". . . . . . . . .",
 ". G . W . W . G .", "W B R W R W R B W", ". G . W . W . G .",
 ". . . . . . . . .", ". H . G . G . H .", ". . G . K . G . ."]}
```

解析后：`G` 草丛、`H` 高台、`W` 水域、`B` 桥梁、`R` 遗迹（C5/E5/G5 → 格 ID 38/40/42）、`K` 核心（E1 → 4，E9 → 76）、`.` 平地。`X` 岩壁仅扩展地图使用，引擎需支持其语义但标准图没有。
