# 07 · AI、存档回放、统计与性能

## 1. AI（`nexus/ai/`）

### 1.1 接口

```python
# nexus/ai/base.py
class AgentContext:
    view: Dict[str, Any]            # 该玩家自己的 PlayerView
    defs: DataRegistry              # 公开定义（物种、技能、卡牌、规则集……）
    options: List[CommandOption]    # 当前全部合法命令及其费用——引擎按同一份投影算出，界面列按钮用的也是它

class IGameAgent:
    def decide(self, context: AgentContext) -> GameAction   # 任意阶段（选秀 / 部署 / 对局 / 运行期选择）都走这里
```

AI **只能**拿到这三样东西，不含任何对手私有信息。禁止访问 `GameState`、禁止使用 `random` 模块、禁止消耗游戏 RNG。`tests/test_isolation.py` 用 AST 检查 `nexus/ai`（以及 `nexus/presentation`）不导入 `nexus.core.model` / `nexus.core.engine.rules_engine`。运行期的选择（强化、裂隙、战斗惯性）没有单独的接口：它们本来就是合法命令里的 `CHOOSE`，与其它命令一起在 `options` 里。

**与设计初稿的差别**：初稿是 `decide(view, defs)` 两个参数；实现多给了 `options`，AI 不必自己再枚举一遍合法命令（那需要导入规则引擎，正是隔离守卫禁止的）。

### 1.2 RuleAgent 决策流程（行动阶段）

模块分工：`knowledge.py` 由投影推出局面理解（每个决策新建一个 `Board`：站在某一格的已知威胁、到各格的步数、暗格里是什么的概率、每个单位当前的目标格、能让敌方宣言失效的格）；`nav.py` 是只看投影的棋盘几何；`evaluator.py` 按行动种类把命令分给 `score_map.py`（移动 / 探索 / 侦察 / 唤醒 / 共鸣）、`score_combat.py`（强袭与攻击技能）、`score_support.py`（自身与友军技能、卡牌、培养、蓄力、警戒、弃牌转换、链接）去估"局面价值"。

1. **候选就是引擎给出的全部合法命令**（与界面用的同一份），**不另行剪枝**。初稿写了"移动只保留能改善评估的终点"之类的剪枝；实现时没有做——逐条打分足够快（T36 的 100 局里最长的一次决策 38 ms，目标 200 ms）。
2. **逐条打分**：`分数 = 局面价值的估计 + 每 AP 成本 × AP + 每 EP 成本 × EP`。AP / EP 成本对所有命令统一在这里加上（费用取自 `CommandOption.cost`，含疲劳与减免）；各类行动的评分函数只估局面价值。伤害用 `core/engine/forecast.py` 对已揭示目标估一个范围；未知内容按规则书 §2.2 的公开放置数量作先验、L1 线索作似然估期望（线索不是一一对应，见 `ai_weights.json` 的 `clue_likelihood`）。
3. **优先级靠量级体现**，不是另写一层规则：完成宣言 1000 > 反制敌方宣言 500 > 脱离致命威胁 200 > 击倒 80 > ……
4. **取分最高的一条**；平分按命令的稳定键（`GameAction.sort_key()`）取第一条。不使用随机，同一份投影永远给出同一个决定。
5. **什么时候结束轮次**：没有任何一条的分数大于 0（`END` 恒为 0）时，AP 已经没有"划算"的用法——但 AP 不跨轮保存，所以只要还有付得起、局面价值为正的命令（典型是疲劳之后要 2 AP 的探索），就挑价值最高的做；连这样的命令也没有才交 `END`。
6. **上限**：控制器保证每轮最多 32 条命令（`ai.max_commands_per_round`），超过即改交 `END` 并记入 `capped_commands`；AI 给出不合法命令时记入 `illegal_attempts` 并替它结束轮次（防死循环）。

### 1.3 权重（`nexus/ai/ai_weights.json`）

它是 AI 的调参文件，**不是规则数据**：不进 `rulesetHash`，改它不影响存档与回放。缺任何一个键都在加载时抛 `WeightsError`。设计初稿表里的 11 项按原名保留：

| 项 | 分 |
|---|---:|
| 完成宣言 `declare` | 1000 |
| 阻止敌方宣言 `block_declaration` | 500 |
| 击倒 `kill` | 80 |
| 每 HP 伤害 `damage` | 8 |
| 治疗每 HP `heal` | 5 |
| 唤醒伙伴 `awaken` | 35 |
| 占领遗迹 `relic` | 30 |
| 探索资源期望（细分为 `item_value` 14 / `fragment_value` 10 / `rift_value` 25） | 12 |
| 靠近目标每格 `step` | 3 |
| 每 AP 成本 `ap` | −5 |
| 陷阱风险 `trap_risk` | −10 |

实现时按这 11 项的量级另补了一批（都围绕它们标定）：脱离致命威胁 `survival` 200、紧急唤醒 100、进化 40、专精 18、链接 25，以及威胁、掩护、情报、异常、暗格先验等小项；全部列在文件里，每一项都带说明。`scale`（10）是打分的整数刻度。强化的固定估值不在权重文件里，在 `augments.json` 的 `ai_value`。

### 1.4 各阶段的策略（`phases.py`）

| 阶段 | 策略 |
|---|---|
| 选秀 | 明牌按面板估值（HP + 3×ATK + 2×ARM + MOV + 技能威力，再看射程、进化空间与移动类型）；暗牌按"剩余池里与公开的定位 / 属性 / 移动类型相符的宝可梦"取平均；另加阵容的属性与定位覆盖 |
| 部署 | 起点选"离中央遗迹近、周围未探索的暗格多"的格；潜伏伙伴选皮厚或机动性高的，放在起点旁边（唤醒只要 1 AP） |
| 强化 / 裂隙 | `ai_value` 加眼下的修正（孤高王者看指定单位的攻击、最终共鸣看 RP……）；放弃裂隙固定记 4 分，所以只有候选都不值 4 分时才放弃 |
| 战斗惯性的免费移动 | 只看站位好不好；没有一站比不动强的就跳过 |
| 结束轮次 | 见 1.2 第 5 步 |

### 1.5 运行方式

`app/agents.py` 的 `AgentRunner` 用 `QTimer.singleShot` 逐条请求决策（每次一条命令），决策在界面线程同步完成，不阻塞事件循环；人机对局里两步之间默认停 400 ms，等待期间顶栏显示"AI 思考中"。人机模式默认 AI 执红方，可在新对局对话框切换。难度只提供"基础"。

## 2. 存档（`app/save_service.py`）

- 文件：`saves/<YYYYmmdd_HHMMSS>_<seed>.json`（同一秒内的第二份加序号，不覆盖）。内容：`schema_version`、`ruleset_hash`、`engine_version`、`saved_at`、`options`（对局选项：双方的自动拦截开关）、`settings`（界面侧的设置：AI 执哪几方、观战坐在哪一侧）、`state`（完整状态，`history` 与公共日志都在里面）。
- **只在事务边界保存**：控制器给出的每个状态都在事务边界上；`PendingChoice` / `AUGMENT_CHOICE` 中间也能存，`pending_choice` 一并序列化。界面上的入口：对局屏的"保存"按钮；对局没结束就关窗口时先问要不要保存。
- 原子写：同目录写临时文件 → `flush` → `fsync` → `os.replace`。设置文件（`saves/settings.json`）也走同一个 `write_atomic`。
- 加载：校验 `schema_version`、`ruleset_hash`（文件头与状态里各一处）、全部不变量、哈希链的最后一位（`history[-1].hash` 必须等于读进来的状态的哈希——文件被改过、或不是在事务边界上保存的，都对不上）；不匹配就拒绝并说明原因，**不覆盖**磁盘上的任何文件，不做隐式迁移。读不了时界面弹提示，窗口停在原来的样子。存档不像回放那样从头重放一遍命令：存档本来就是"接着下"用的，之后每一步的哈希都从它算起。
- 存档是本机的明文文件，里面有双方的完整状态（含隐藏信息）——它不是防作弊机制。界面上这么说：存档列表上方的一句话、保存后状态栏里的一句话。
- 存档列表不显示文件名：文件名带 seed，而正式对局里 seed 要到结局才公开。

## 3. 回放（`app/replay_service.py`）

- 回放文件：`replays/<时间戳>_<seed>.json` = `{schema_version, ruleset_hash, engine_version, exported_at, seed, options, commands[], hashes[], finished, result}`。`commands` 是全部已接受的命令（选秀、部署、对局、选择），`hashes[i]` 是第 i 条命令之后的状态哈希——**连同引擎随之自动执行的轮始 / 轮末事务**。
- 校验：用同一个 seed 与对局选项重新开局，逐条 `apply`，每条之后比对哈希；任何一条被拒绝、或哈希不一致，立即报错。
- `ReplayPlayer`：在一份**已经校验过**的回放上前进 / 后退（`seek`、`step_forward`、`step_back`），每一步在双方各自眼里的 `ViewerEvent`，按视角取投影——`view_for(player)` 是那一方当时自己的投影（按当时的状态重新投影，与他当时看到的完全一样），`spectator_view()` 是全知视图，**只对已结束的回放提供**（没结束就抛错）。
- 界面：开发菜单里有"导出回放"按钮，随时可导出（对局没结束也能导出，回放里只开放玩家视角）；结算屏有"保存回放""全知回放"；主菜单的"回放"列出 `replays/` 里的文件（新的在前），打开时才真正重放并校验。回放屏只读，没有任何提交入口。
- 命令行 `tools/replay_cli.py <回放文件> [--step N] [--spectate]` 校验回放并打印局面摘要，`--save <存档>` 校验存档；退出码 0 表示合格。

## 4. 统计（`core/model_game.py` 的 `PlayerStats`、`tools/ai_batch.py`）

引擎在对局中随手记账（`PlayerStats`，每个玩家一份，随状态序列化、参与哈希）：命令数、按行动种类的次数与 AP 消耗、探索次数、发现的道具 / 碎片 / 裂隙、触发的陷阱、唤醒、进化、装备辉石、造成与承受的伤害、治疗、拦截、击倒、反击。规格书 §15 列的统计与它们一一对应：

| 规格书 §15 | 落点 |
|---|---|
| 轮数、胜利路线 | 结算屏的标题与说明行 |
| 动作数、各类 AP 消耗 | "命令数"行；"AP 消耗"行（合计）与每一方阵容下面的明细（按行动种类拆开） |
| 探索收益、唤醒数量、进化 / 辉石次数、伤害、击杀 | 对局统计表 |
| 强化选择 | "强化"行（个数，悬停看名字）与阵容下面的明细（名字） |
| CP、RP | "最终 CP""存活 RP"（存活单位的 RP 合计）；阵容表里每只单位的 XP / RP |

批量模式 `tools/ai_batch.py` 把一局的观测值写成 CSV 的一行，列：`seed, rounds, winner, first_mover_win, route, reason, p0_activated, p1_activated, p0_kills, p1_kills, commands, illegal_attempts, capped, p0_augmented, p1_augmented, p0_cp, p1_cp, p0_rp, p1_rp, p0_awakened, p1_awakened, p0_evolved, p1_evolved, p0_damage, p1_damage, p0_explores, p1_explores, decide_ms_max, seconds, p0_ap, p1_ap, p0_ap_by_kind, p1_ap_by_kind, p0_items, p1_items, p0_fragments, p1_fragments, p0_rifts, p1_rifts, p0_traps, p1_traps, p0_eviolites, p1_eviolites, p0_augments, p1_augments`（`p*_ap_by_kind` 是 `move:12;skill:9` 这样的串，`p*_augments` 是强化 ID 用 `|` 连起来）。

`tools/ai_batch.py --games 100 --seed 1 --out stats/batch.csv [--workers 4]` 无界面运行 AI 对 AI，汇总先手胜率、结束方式占比、轮数、命令数、激活数量，并检查没有非法命令、没有触发命令上限、全部在 12 轮内终局。**这些是观测值，不把平衡目标视为已验证结果。**

## 5. 性能

| 目标 | 守门方式 | 状态 |
|---|---|---|
| 核心单个行动 ≤ 20ms | `tests/test_perf.py`：500 条随机合法命令的平均耗时 < 20ms（留出 CI 抖动余量，断言均值与 P95） | **未实现（M5）** |
| AI 单次决策 ≤ 200ms | 同上，对 RuleAgent 在典型中局投影上采样 | **未实现（M5）**。顺带观测：T36 的 100 局里最长一次决策约 37 ms（`test_m4_app.py` 顺带计时；机器不空闲，偏保守） |
| 界面操作不因规则计算卡顿 | 投影与合法命令枚举按 revision 缓存；动画期间不重算 | 缓存未做；目前的量级（AI 全量枚举合法命令打分 ≤ 47 ms/次）还看不出需要 |

若深拷贝成为瓶颈，优先手段：状态类加 `__slots__`、把不随事务变化的大对象（定义）移出状态、只拷贝可变部分。**不**以牺牲事务原子性为代价。
