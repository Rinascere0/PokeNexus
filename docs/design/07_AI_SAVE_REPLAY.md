# 07 · AI、存档回放、统计与性能

## 1. AI（`nexus/ai/`）

### 1.1 接口

```python
class IGameAgent(Protocol):
    def decide(self, view: PlayerView, defs: PublicDefinitions) -> GameAction   # 任意阶段（选秀/部署/对局）都走这里
    def choose(self, view: PlayerView, pending: PendingChoiceView) -> List[str] # 运行期选择
```

AI **只能**拿到 `PlayerView` 与公开定义（物种、技能、卡牌、规则集——不含任何对手私有信息）。禁止访问 `GameState`、禁止使用 `random` 模块、禁止消耗游戏 RNG。`tests/test_isolation.py` 用 AST 检查 `nexus/ai` 不 import `nexus.core.model` / `nexus.core.engine.rules_engine`。

### 1.2 RuleAgent 决策流程

1. **候选生成**（`candidates.py`）：由 `legal_commands(view)` 得到全部合法命令，按类别剪枝——移动只保留"能改善评估"的终点（更接近目标、进入遗迹、脱离威胁、进入草丛），探索/侦察保留全部，技能只对合法目标生成。候选按稳定键排序：`(kind 顺序, unit_id, target_tile, skill_id, card_id)`。
2. **逐个评分**（`evaluator.py`）：基于**已知信息**的 1 层推演——用 `preview` 算对已揭示目标的伤害、能否击倒；未知内容按公开总量与已知线索估计期望（例：线索"电磁"的格，按场上剩余雷电球数与电系敌人数估概率）。
3. **规则优先级**（先于分数）：
   - 有命令能立即完成宣言 → 执行；
   - 敌方有宣言 → 优先反制（把单位移到争议遗迹旁、攻击王牌、夺回核心）；
   - 已知威胁可击倒我方单位 → 撤退或治疗；
   - 可击倒目标 → 优先；
   - 唤醒已知伙伴；侦察"电磁"等风险格；探索其他暗格；
   - 争夺遗迹、进化、选强化；
   - 无正收益行动 → `END`。
4. **初始权重**（`ruleset` 之外的 `ai_weights.json`，可调）：

| 项 | 分 |
|---|---:|
| 完成宣言 | 1000 |
| 阻止敌方宣言 | 500 |
| 击倒 | 80 |
| 每 HP 伤害 | 8 |
| 治疗每 HP | 5 |
| 唤醒伙伴 | 35 |
| 占领遗迹 | 30 |
| 探索资源期望 | 12 |
| 靠近目标每格 | 3 |
| 每 AP 成本 | −5 |
| 陷阱风险 | −10 |

5. **平分**：按稳定键取第一个。若将来引入随机打破平局，必须用独立 AI RNG。
6. **上限**：每轮最多 32 条命令，超过立即 `END` 并写入对局统计（防死循环）。

### 1.3 各阶段的策略

| 阶段 | 策略 |
|---|---|
| 选秀 | 明牌按面板估值（HP + 3×ATK + 2×ARM + MOV + 技能威力）并考虑阵容属性覆盖；暗牌按定位/属性的先验估值 |
| 部署 | 起点选"距中央遗迹近、周围暗格多"的格；潜伏伙伴选 HP 高或有机动性的一只，放在距起点 2 格内 |
| 强化选择 | 按池的固定估值表选最高（如共同进退 > 能量储备 > …），孤高王者/最终共鸣指定 RP 最高的单位 |
| 裂隙 | 同上 |
| 结束轮次 | 当最高分 ≤ 0 且 AP 不足以做任何正收益行动 |

### 1.4 运行方式

`app/agents.py` 的 `AgentRunner` 用 `QTimer.singleShot` 逐条请求决策（每次一条命令），决策在界面线程同步完成（目标 < 200ms，实际远低），不阻塞事件循环；等待期间显示"AI 思考中"。人机模式默认 AI 执红方，可在新对局对话框切换。难度只提供"基础"。

## 2. 存档（`app/save_service.py`）

- 文件：`saves/<时间戳>_<seed>.json`。内容：`schema_version`、`ruleset_hash`、`engine_version`、`state`、`history`、`settings`（含拦截开关）。
- **只在事务边界保存**（`PendingChoice` 状态也可保存，`pending_choice` 一并序列化）。
- 原子写：同目录写临时文件 → `flush` → `fsync` → `os.replace`。
- 加载：校验 `schema_version`、`ruleset_hash`、基本不变量；不匹配则拒绝并提示，**不覆盖**已有存档，不做隐式迁移。

## 3. 回放（`app/replay_service.py`）

- 回放文件：`replays/<时间戳>_<seed>.json` = `{schema_version, ruleset_hash, seed, options, commands[], hashes[]}`。`commands` 即全部已接受命令（选秀、部署、对局），`hashes[i]` 为第 i 条后的状态哈希。
- 重放：`new_game(seed, options)` 后逐条 `apply`，每条后比对哈希，不一致立即报错。动画与显示时间不参与哈希。
- 视角：玩家视角回放复用投影（可选观看哪一方，仍受情报规则约束）；**全知回放只在对局结束后允许**。
- 导出：对局结束后由历史直接导出；命令行 `tools/replay_cli.py <file>` 可无界面校验。

## 4. 统计（`core/stats.py`、`tools/ai_batch.py`）

每局记录：轮数、总行动数、各类 AP 消耗、探索收益（道具/碎片/裂隙/陷阱）、唤醒数量、进化/辉石次数、伤害输出、击杀、强化选择、最终 CP、各单位 RP、胜利路线。界面结算屏展示；批量模式输出 CSV 列：`seed, rounds, winner, first_mover_win, route, p0_activated, p1_activated, p0_kills, p1_kills, commands, illegal_attempts, augmented…`。

`tools/ai_batch.py --games 100 --seed 1 --out stats/batch.csv` 无界面运行 AI 对 AI，统计先手胜率、路线占比、激活数量、对局长度。**这些是观测值，不把平衡目标视为已验证结果。**

## 5. 性能

| 目标 | 守门方式 |
|---|---|
| 核心单个行动 ≤ 20ms | `tests/test_perf.py`：500 条随机合法命令的平均耗时 < 20ms（留出 CI 抖动余量，断言均值与 P95） |
| AI 单次决策 ≤ 200ms | 同上，对 RuleAgent 在典型中局投影上采样 |
| 界面操作不因规则计算卡顿 | 投影与合法命令枚举按 revision 缓存；动画期间不重算 |

若深拷贝成为瓶颈，优先手段：状态类加 `__slots__`、把不随事务变化的大对象（定义）移出状态、只拷贝可变部分。**不**以牺牲事务原子性为代价。
