# Pokémon Nexus · 宝可梦超融合
## Agent 开发规格书 V2.1

**配套规范：`RULEBOOK.md` V2.1。两份文件必须一起交给开发 Agent。** 本文件规定技术实现及玩家规则的机器可执行解释；单位、卡牌、技能、进化、强化、融合数值直接以规则书表格为唯一数据源，不从宝可梦正作推断。若实现发现矛盾，以本文件的明确边界判定为准，并同步修订规则书。禁止用占位逻辑冒充完成。未验证的平衡参数均可配置。

## 1. 交付目标与边界

实现一个能从选秀开始、完整打到胜负结算的可运行 Unity 2D 桌游原型。默认 Unity 6 LTS 系列已安装版本，C#、UGUI、2D 无物理依赖；不强制特定补丁版本。若已有项目，先检查 ProjectVersion.txt、Packages/manifest.json 和现有代码，沿用兼容版本，不擅自重建。无项目则新建 2D 项目，采用内置 UI 和程序化占位图形；不依赖外部宝可梦资源、网络或付费插件。使用名称作为测试标识，商业化资源不在交付范围。

必须包含：完整12只基础单位及全部列出进化形态；固定地图、确定性随机布局、6明6暗蛇形选秀、秘密部署、双人交替行动、AP/EP/疲劳、情报和遭遇、技能及战斗、卡牌、成长、全部列出强化及融合、天气及局部场地、四条仪式胜利和全灭及终局评分、双人热座模式、基础规则AI、存档及回放、自动化测试。不得擅自缩成7×7或删除核心系统。可分阶段交付，但最终验收以此完整范围为准。

不包含：联网服务、商业美术、动画大制作、正作完整属性表、全国图鉴、训练强化学习、中立NPC、Mega/极巨化、地图编辑器。架构应允许后续扩展。

## 2. Agent 工作方式

1. 阅读两份文档，建立需求追踪表（规则章节→数据/系统→测试）；列出已有项目约束。
2. 先建纯C#核心及测试，再建UI；不从UI写规则。
3. 依序完成数据校验、状态机、地图及选秀、行动及情报、战斗、成长卡牌强化、胜负、AI、UI、存档回放。
4. 每阶段运行可用的编译和测试；修复失败再进入下一阶段。若缺少Unity运行环境，交付项目及命令，明确哪些测试实际未运行；不声称通过。
5. 最终提供启动方式、控制说明、测试报告、已知问题、未实现项及版本号。不随意改变规则；平衡修改必须记录于 CHANGELOG。

## 3. 工程结构

```text
Assets/
  Scripts/
    Core/         # 纯C#，禁止引用UnityEngine
      Model/      # GameState, PlayerState, UnitState, BoardState
      Rules/      # ActionValidator, RulesEngine, RoundSystem, VictorySystem
      Systems/    # Combat, Visibility, Movement, Growth, Card, Augment, Fusion, Environment
      Data/       # DefinitionRegistry, schema, validation
      Random/     # PCG32 deterministic RNG
      Serialization/
    Application/ # MatchController, IGameAgent, SaveService, ReplayService
    AI/          # RuleAgent, UtilityEvaluator
    Presentation/# BoardView, HUD, DraftView, SetupView, HandoffView, UnitPanel, HandView
    Editor/      # 自动生成场景/数据校验菜单
  StreamingAssets/Nexus/ # JSON definitions, ruleset, map
  Scenes/Bootstrap.unity
  Tests/EditMode/
  Tests/PlayMode/
```

Core.asmdef 设置 noEngineReferences=true；Application 依赖 Core；Presentation 依赖 Application/Core 的只读投影与命令 DTO；AI 仅接收 PlayerView 和 PublicDefinitions。规则核心无 MonoBehaviour、Unity Random、Time、协程、物理、网络、浮点伤害运算；动画不得改变规则结果。可采用 System.Serializable DTO 和 JsonUtility 适配层或项目已有 JSON 库；若使用字典需序列化成排序数组。规则定义不可变，运行状态可深拷贝。

## 4. 类型与状态

坐标内部 x,y∈[0,8]，y=0为第1行，x=0为A列；格ID=y*9+x。邻接次序固定上、左、右、下（过滤越界）；所有无显式选择的目标按格ID升序，再按单位ID。单位ID由选秀槽产生，固定不随进化改变；玩家0蓝、1红。

```csharp
public enum Phase { Draft, Deploy, RoundStart, AugmentChoice, Action, PendingChoice, RoundEnd, Finished }
public enum Terrain { Plain, Grass, High, Water, Bridge, Relic, Core, Wall }
public enum ContentKind { None, Empty, DormantUnit, Item, Fragment, Voltorb, Decoy, Rift }
public enum IntelLevel { Unknown, Sensed, Identified, Revealed }
public enum UnitLife { Dormant, Active, Defeated }
public enum ActionKind { Move, Scout, Explore, MoveExplore, Awaken, BasicAttack, Skill, Draw, PlayCard, Learn, Charge, Evolve, UnequipEviolite, Specialize, Claim, Guard, DiscardForEnergy, Link, Declare, End, Choose }
```

GameState: schemaVersion、rulesetHash、seed、rngState、revision、phase、round、priorityPlayer、activePlayer、draftOrder/index、draftSlots、players[2]、units[12]、tiles[81]、deck（有序卡实例ID）、discard、weather、pendingChoice、winner/result、events。初始 round=0；选秀完进入部署；双方部署确认后 round=1。

PlayerState: id、rosterIds、AP、ended、hand（卡实例）、fragments、CP、augmentIds、augmentCounters、fusion、victoryDeclaration、extraAPUsed、freeActionUsed、discardUsed、foundPartnerIds、privateIntel、lastKnownUnits、privateNotes。手牌/碎片/强化不公开具体值（手牌数量公开，碎片仅本人）。

UnitState: id、owner、speciesId、life、position(nullable)、hp/maxHp、atk/arm/mov、ep/maxEp、xp/rp、contributionKinds bitmask、skills、revealedSkillsByViewer、equipment、specialized、evioliteRemovedRound、activeActionCount、damageActionCount、reactionUsed、guarded、statuses（kind/source/remaining）、shield、movementBonus、perRoundCounters、relicContributionIds、healingRemainder/interceptRemainder。休眠HP为满、EP=0；激活时EP=2。击倒 position=null，保留历史ID。

TileState: terrain、content(kind,payload)、occupantId（仅激活）、effect(kind,owner,remaining)、claimOwner(nullable)。休眠单位存在于 content，不同时存在于 occupant。清理后 content=None；Empty 表示尚未清理的空格。禁止两层同时有单位或资源。IntelRecord: tileId、level、knownContentSnapshot、observedRevision；过期记录不自动更新秘密变化。UnitIntel: unitId 或匿名token、speciesKnown、lastPosition、lastSeenRevision、knownStats、knownSkills、currentVisible。匿名token稳定且不得泄漏真实ID。

GameAction: actorPlayer、expectedRevision、kind、unitId?、targetTile?、targetUnit?（只能使用投影公开的ID/token）、path[]、skillId?、cardInstanceId?、choiceIds[]、route?。命令不携带伤害、费用、随机结果。ActionResult: accepted、publicErrorCode、newRevision、eventsByViewer、nextPhase、nextActor。拒绝命令不改变状态/RNG，不泄漏隐含对象。规则引擎按 revision 串行执行；重复/过期命令拒绝。

## 5. 数据定义与配置契约

全部原型内容录入JSON，ID 使用稳定 snake_case；名称仅显示，不参与逻辑。DataRegistry启动校验：ID唯一、引用存在、进化无环、数值非负（威力可负）、地图81格、卡库数量40、基础单位12、进化技能可解析、每池强化至少3。卡牌、技能和强化定义使用组合效果，特例可注册命名 handler，禁止为每只宝可梦写一个 MonoBehaviour。

```json
{
  "schemaVersion": 1,
  "id": "thunderbolt",
  "name": "十万伏特",
  "ap": 3, "ep": 2,
  "element": "electric",
  "target": {"shape":"line","range":4,"projectile":"piercing","allowUnknown":true},
  "effects": [
    {"op":"damage","power":2},
    {"op":"status","kind":"electrified","duration":2,"condition":"positive_hp_damage"}
  ]
}
```

SpeciesDef: id/name/types[]/role/movementType/hp/atk/arm/mov/initialSkills[]/evolutionOptions[]。EvolutionDef: from/to/xpCost/fragmentCost/hpDelta/statDelta/newSkill/typeOverride/movementOverride。SkillDef: ap/ep/element/shape/range/projectile/damagePower?/effects[]/targetFilter/reactionPolicy。ItemDef: count/ap/targetFilter/effects/consumeOnSuccess；进化石走 Evolve 同一 handler。AugmentDef: tier/trigger/condition/effect/limit；FusionDef: requiredTags/trigger/effects/limit。Ruleset: AP schedule、handLimit、maxRounds、XP/RP阈值、所有地图数量及状态时长。完整数据按规则书逐行生成，不允许只生成示例对象。技能效果关键字：damage, fixed_damage, heal, restore_ep, shield, status, push, create_field, scout, move_bonus, delayed_damage。效果触发顺序按声明数组，目标顺序固定。

## 6. RNG、地图生成及公平性

使用PCG32（64位状态/增量，显式 unchecked 溢出，固定参考算法），随机整数用拒绝采样而非模偏差；Fisher–Yates 从末尾往前洗牌。禁止调用系统随机。所有 RNG 消耗只发生于初始化、系统抽牌及强化候选生成，不发生在校验/预览。记录初始 seed 与所有命令，可重放。生产热座 seed 对玩家隐藏至结局。

固定地图逐行解析规则书；初始特殊格及水域 content=None，其余 Empty。选秀池以规则书顺序生成12槽，洗牌后前6为明牌；身份顺序对暗牌拥有者之外隐藏。公共牌库用规则书卡牌顺序生成实例，洗牌；依 A/B 交替各抽3张。初始伙伴从各自选秀顺序均匀抽取。部署分别由A/B秘密提交初始格、潜伏单位和格，不展示给另一方。

自动布局算法：初始/潜伏已提交后，先在各自前三行选择两只区域伙伴的格，确保至少一个距初始≤3；再将四只失散伙伴均匀随机分配到第4、6行合法格，不与已有内容重叠，每行每方各一只。随后在上半区(1–4行)及下半区(6–9行)分别放4道具、3碎片、2陷阱、1裂隙。道具两侧各含伤药、能量饮料及从剩余4张无放回抽2张；两侧陷阱合计3雷电球+1拟态。确保每方初始格3距离内至少一个道具或碎片，必要时交换同侧资源与空格（候选随机）；若无法满足则重生成自动部分，最多100次，失败给明确 SetupError 并允许重选部署。资源只能放 Empty 非水域、非特殊格。四只失散伙伴指每方两只中央伙伴加两只区域伙伴（计分时所有四只系统随机伙伴）；潜伏伙伴也可提供发现RP但不计找到失散伙伴VP。初始激活棋子 occupant，其他单位 content=DormantUnit。

## 7. 状态机及命令处理

Draft：仅当前选秀玩家可选未选槽；12次后进入 Deploy。Deploy：双方独立提交合法布置（初始抽取已完成），均完成才生成剩余地图。RoundStart：设置AP、恢复激活EP（首轮除外）、重置计数、免费抽牌；处理已到期预知未来，再检查全灭、仪式失效；第2/5/8轮进入 AugmentChoice，双方秘密选择后同时应用，先按玩家ID再效果顺序结算；其他直接 Action。每轮先手=(round-1)%2。

Action：接收合法命令→支付AP/EP及疲劳→执行→清理死亡→刷新控制与可见性→取消失效仪式→检查全灭→切换到未结束另一玩家（若另一方已结束仍为当前方）。AP=0不自动结束，因为可能有一次免费侦察；UI提供 End；AI无合法正收益行动则 End。End 标记 ended=true，不改变其他玩家状态；双方 ended 后 RoundEnd。PendingChoice：裂隙强化、满技能槽替换、进化分支、融合选项等需要选择时只允许当前决策者提交 Choose；对局不切换行动者直到完整事务结束。预先已知的选择（分支、替换、指定单位）应随初始命令提交，只有新发现裂隙使用 PendingChoice。无需倒计时的热座可手动选择；AI选最高估值。取消未支付的选择不扣费，支付后的裂隙必须选择。Finished 禁止任何改变规则状态的命令。

RoundEnd：按单位格ID顺序计算轮末异常/火焰/草场，固定伤害与治疗先按效果序列执行，死亡立刻移除但全灭检查在整个轮末事务末尾；随后刷新控制、累计CP；递减时长、清理护盾、警戒与移动增益、处理冰面消失，重新检查控制、取消失效仪式；全灭优先，检查到期仪式，然后第12轮评分，否则 round++。宣言持续到第R+1轮完整轮末（不是下一轮开始）。若双方同一事务全灭平局。

## 8. 合法行动与费用

ActionValidator 从 PlayerView 产生可展示的命令，真实引擎再次验证。不能因秘密占用、陷阱属性、隐藏护甲改变 UI 目标合法性。移动经过己方已知可通行格时，若实际遇到新隐藏敌人，在前一格停止，揭示碰撞方身份给双方，正常扣费，不返还移动；不穿越。路径必须由客户端提交，逐步校验邻接、公开地形、已知阻挡，不能仅验证终点。飞行与穿墙可以经过岩壁但不能在其停留；飞行可过水并停留，穿墙不可过水；冰面允许陆地经过或停留。若路径中途触发警戒、死亡或移动禁止，停止余下移动；已付费不退。

费用：baseAP+疲劳(行动次数≥2时+1，孤高王者第三次豁免)+明确修正，普通最低1；第六感明确免费侦察覆盖疲劳，但仍增加行动计数，每方每轮仅一次免费主动命令。移动探索按一次疲劳；卡牌由指定单位承担疲劳，天气/抽卡/链接/宣言不计。EP=max(0,baseEP+感电−减费)，仅技能触发感电及相关减费；基础攻击非技能。扣费成功才增加计数与消耗一次性减免。主动伤害行动每单位每轮最多2次，强袭、范围、预知未来施放均计，反击不计。治疗满血、恢复满EP、重复已知技能等无有效目标的卡牌可拒绝，不消耗。非伤害技能施加异常或场地不计伤害次数。基础攻击允许对任意相邻格强袭，不可直接攻击自己。

侦察：目标距离1（全域感知+1），可对未清理格、草丛可疑格或当前可见但未揭示敌人；已L3且未变化不能再次侦察。搜索、探测仪对各合法格分别提升一次；两个目标不得重复。探索只允许相邻未清理格，危险首次接触标记为已接触，第二次探索安全拆除。Awaken要求已L2以上己方休眠单位相邻；与Explore自动唤醒等价，但不能用于敌方。成长奖励给执行唤醒的单位，不给被唤醒者。无主动单位时不能移动/攻击，但仍可抽卡、结束；为防软锁，允许2 AP紧急唤醒一只己方休眠单位（玩家动作无疲劳，随机选择并激活，双方公开位置及身份），每方每局一次，仅当己方激活数=0且仍有休眠时。无激活单位不是全灭。

## 9. 情报隔离与日志

VisibilitySystem 每次事务后重算可见范围，原始 GameState 不传给表现层/AI。PlayerView 包括己方激活单位完整数据、己方已知休眠伙伴、私人情报、公共地形/已公开清理、公共AP/CP/轮次/手牌数/宣言、可见敌人及已知档案；不可包括敌方秘密手牌、强化、XP/RP（宣言相关数值除外）、未展示技能、未知休眠位置、隐藏当前HP、真实随机状态。对手总RP/王牌进度只显示已公开下界，不显示精确秘密数值。已揭示当前可见敌人的HP等面板更新；离开视野后只留历史快照。L2不含精确HP。地图线索：电属性单位/雷电球=电磁；幽灵单位/碎片/裂隙=能量；其他单位/拟态=生命；道具=物资；空=无反应。优先级电>幽灵>其他。L2对拟态显示危险而非真实生命，L3明确类型。

暗格强袭/区域攻击的精确反馈只给攻击者；被击中的单位拥有者必知其单位状态及攻击方向/属性定位，不自动知道敌人位置以外细节。主动伤害技能使施法者身份及位置对受击方揭示直到其下一次主动移动或轮末（先到为准）；普通攻击只给方向和属性定位，若视野本身足够则正常揭示。视野内施法者使用的技能公开；可见装备同理。探索所得卡牌身份不公开。陷阱爆炸只对攻击者给精确来源；他人仅按视野看见攻击者受伤及异常事件，清理状态可以公开。所有事件由真实 GameEvent 派生 ViewerEvent，不直接发送原始字段。公共记录仅：轮次、行动类型（无秘密目标）、公共控制、宣言、击倒数量；可见位置/单位按观测附加。私密侦察不公开坐标。

测试隐藏信息时使用成对状态：仅交换两个未知格真实内容，未探索前A的序列化 PlayerView、合法命令集合、预览和错误码必须完全一致。AI必须无法访问 GameState。热座交接先清屏遮罩，确认后才加载下一玩家投影；禁止通过回退键显示前一方私密日志。存档本地包含全状态，非防作弊机制，UI需提示。

## 10. 战斗结算精确规则

1. 技能目标：近战指定四邻一格；直线选择方向及长度1..N，投射首个单位/休眠内容阻断，贯穿穿单位；岩壁阻断且不受伤；区域周围自动覆盖所有敌方格及未知内容，友军免伤；抛射/距离单体不要求视线（只要求目标已揭示，岩崩允许选未知格）；全图只允许当前已揭示敌方目标。直线允许攻击未知格；空格不阻断，普通资源/陷阱可被命中但不阻断射线。被动草丛隐匿不等于休眠。攻击路径经过未知内容可以实际命中，不能预先泄漏是否阻挡。
2. 生成命中快照，针对投射检查防御拦截：被攻击的激活单位相邻己方ARM≥1且有EP和反应次数、非睡眠的单位按格ID首个拦截，改为该单位受击，支付1 EP和反应次数；拦截不要求攻击者相邻，不能再次拦截。拦截统计实际HP损失，不计护盾吸收。
3. 每个目标应用规则书伤害公式，属性免疫优先；守住消耗并阻止该次直接伤害和附带异常，护盾吸收其余。固定伤害（含雷电球）不触发反击；默认状态附加需造成正HP伤害，场地创建即使命中被护盾抵消也执行。休眠敌人中性属性受击，存活且本次伤害命中即唤醒，本次无反击；未造成HP伤害仍唤醒。己方休眠不受伤。攻击非单位内容按规则书，爆炸只对施法者/攻击者结算一次每雷电球。AOE同一目标仅命中一次；如多个陷阱，全部结算，攻击者死亡不取消已提交的剩余命中。
4. 推动：沿攻击者到目标的主轴（绝对差较大轴，平局x轴）远离攻击者一格，必须合法空格；无法推则无额外伤害。推拉立即更新站位与控制。反击根据推后距离判定。守住、护盾、感电等按规则书持续时间；睡眠在任何正HP损失后解除。异常持续时间计当前轮末在内。状态来源用于伤害归属；寄生/毒/灼烧击杀归属施加者，即使施加者已死亡也记玩家击杀，死者不再获得XP/RP。无归属环境或自爆造成死亡仍计对方击杀数，但不产生单位RP。
5. 全部直接命中后依格ID处理反击候选；攻击者或目标死亡、距离不符、无EP、已用反应、休眠/睡眠均不触发；电光一闪及延迟技能不触发。反击威力−1，以目标为新攻击者，不再触发反应/连锁。警戒进入四邻触发同一反应，多个按格ID，死亡即停止移动。
6. 元素反应每主动命令最多一次，电命中潮湿目标后选最小格ID相邻潮湿敌人固定1伤；水技能在命中格清火并设置潮湿；晴雨威力修正只施于技能，不施普通攻击。晴雨开始替换前一状态，雨立即清火。火焰每单位每轮总计一次伤害。冰面消失时按距离/格ID找合法已清理空格，不要求路径；无则环境击倒。
7. 击倒移除、奖励、增益触发、情报、控制更新、胜利检查。单次事务效果队列最大256事件，超限视为规则异常并回滚，测试必须覆盖。效果本身标注 originActionId、sourceUnitId、isReaction、isChain，防止递归触发。延迟技能保存施放时ATK、威力、增益及原目标格/ID，下一轮开始仅目标仍存活且位于原格才命中，防御和属性取结算时状态；施法者死亡不取消；不触发反击。

## 11. 成长、牌库、强化、融合的实现

GrowthSystem：事件驱动XP/RP，所有来源有去重键。发现伙伴以partnerId，资源以tileId，遗迹以(unitId,relicId)，首次进化以unitId（第二次无额外RP），击杀以victimId。每轮资源XP计数≤1；所有XP只奖励活着的执行者。治疗和拦截累计实际HP变化，每达到3给1 RP且每轮每类≤1；余数保留0..2，超出当轮上限的完整阈值丢弃。专精和辉石不产生RP。进化保留伤势差（当前HP+2）、EP/状态/位置和已有技能；新属性/移动类型即时应用，若当前位置非法则拒绝（原型进化均不导致非法）。进化石通用，不模拟正作石头限制；碎片进化与卡牌进化二选一。进化必保留新增专属技能，满槽时提交替换非专属技能；基础2技能可替换但至少保留一个伤害技能（基础攻击不算技能）。辉石可移除，不退卡。专精EP上限不立即补EP；上限增益可叠加能量储备。所有HP/EP恢复截断最大值。

CardSystem：卡实例唯一ID；地图卡为独立实例，不从公共牌库扣除。使用后进入弃牌；学习机成功才消费。抽牌满手跳过且不移除牌库首牌；额外抽牌若满手/空牌库拒绝。地图道具满手时保留内容，后续探索可重新获取。资源回收仅伤药、能量饮料、烟雾弹、探测仪触发，不含进化、学习机或天气。弃牌转换扣1 AP及单位疲劳，恢复1 EP，每轮一次，非满EP方可用。

AugmentSystem：普通/高级/终局候选分别从对应池随机不重复抽3。裂隙候选来自普通+高级尚未拥有池；若不足3则全给，若为空给1碎片；候选生成不改变对手视图。已拥有的强化不再出现；孤高王者/最终共鸣的单位目标在选择时提交；最终共鸣若只有一只活跃单位则只给一只，零只则无效果。强化选择同时锁定后生效，按玩家ID顺序应用。所有每轮一次触发均以玩家为范围（坚守阵地明确每个遗迹单位一次），除规则另述。先发制人仅首个符合条件的伤害命中获得+1，不给AOE全部目标；攻守转换仅普通反击而非拦截；空无之中只累计本人首次清理Empty。共同进退奖励在行动完成后发放，额外AP上限2；免费移动由玩家选择合法四邻或跳过，通过PendingChoice，不计疲劳且不触发警戒以外的移动奖励。草木皆兵/坚守阵地可叠加但护盾上限3。

FusionSystem：建立时检查第5轮及以后、两不同己方激活单位、未建立过、属性/定位匹配；同一链接仅一次触发/轮，距离在触发时检查曼哈顿≤4。建立后属性变化不解除已有链接，但具体触发仍需满足技能属性。共同成长的额外XP不再触发自身。导电网络替代普通传导，若无相邻潮湿敌人不触发；绿洲替代潮湿而非并存；火翼只修正火属性伙伴首个符合条件技能的直接伤害。所有链接拥有者可见，敌方在效果首次触发后知其类型（不必揭示不可见伙伴位置）。

## 12. 控制和胜利

Relic/Core 的 claimOwner 只在 Claim 命令时设置，必须有己方激活单位占据且四邻无激活敌人。每次位置、生命变化立即重算：不满足则清除，不因争议解除自动恢复。遗迹贡献仅在 Claim 时领取；核心不提供XP/RP/CP。隐藏激活敌人也会争议控制；UI公开争议事实但不暴露具体敌人。CP轮末每稳定遗迹+1，不受单位数量加成。己方核心可占领阻止敌方，但无VP奖励。

VictoryDeclaration: route、declaredRound、targetUnitId?、requiredTile?、valid。支付1 AP宣言；条件即时检查，任何事务内位置/死亡/控制变化使维持条件失败即取消（即使该事务后重新满足也取消）；同一玩家不能覆盖现有仪式，可待失败后重新宣言。王牌限定E5。团队总RP只计激活存活；路线D击杀数为对方Defeated数量；全灭包含休眠单位。宣言R≤11，完成于R+1轮末，优先检查全灭；双方完成比较VP→存活数→总HP→平局。强制终局同一比较规则。若一方单独完成，不比较VP。总HP包含仍存活休眠单位。

## 13. UI/UX及场景流程

Bootstrap启动：主菜单（新游戏、继续、回放、退出）；新游戏选择本地双人/人机、难度（基础AI）、可选测试seed（开发模式）；进入选秀。DraftView显示12槽、明/暗标签、双方已选记录、轮到谁；暗牌选中后交接遮罩，拥有者可查看。DeployView仅显示己方合法起点、潜伏伙伴选择及距离提示，确认后交接。BattleView显示9×9棋盘、公共AP及轮次/天气/CP、个人手牌及碎片、单位面板/HP/EP/XP/RP/疲劳、情报手册、技能与合法行动、结束轮次、胜利条件、日志。通过图标+文字区分地形和阵营，不仅靠颜色。

操作：点击己方单位→选择行动→高亮目标/路径→展示费用和已知预览→点击确认→提交命令。Esc/右键取消未提交操作。未知目标只显示可能风险，不显示真实命中/伤害；已知伤害预览不包括未知强化。选址路径由 BFS（按公开投影）生成并可预览。使用卡牌需选择合法单位；进化、专精、技能替换、链接和强化使用弹窗；明确剩余AP及疲劳附加。End需确认若仍有AP，交接屏不可查看上家信息。动画事件队列结束后启用输入；跳过动画不影响规则。结算面板显示获胜路线、VP拆分、双方完整阵容、统计及重新开始/保存回放。

分辨率目标1920×1080及1280×720可用，Canvas Scaler，棋盘等比；鼠标可完整操作，键盘Esc与确认；不要求移动端。提供开发菜单：固定种子、跳过动画、加载测试场景、导出回放；正式对战默认关闭全图调试。

## 14. AI

IGameAgent.Decide(PlayerView, IReadOnlyList<PublicAction>, PublicDefinitions) 返回一个合法命令；禁止访问核心私有状态或真实随机。基础AI：优先处理胜利反制与宣言；危险时撤退/治疗；攻击可击倒目标优先；优先唤醒已知伙伴，侦察电磁等风险格，探索其他暗格；争夺遗迹、进化和合适强化；没有正收益行动结束轮次。评估初始权重（可调）：完成宣言1000、阻止敌方宣言500、击倒80、每HP伤害8、治疗5、唤醒35、占领遗迹30、探索资源期望12、靠近目标每格3、每AP成本−5、陷阱风险−10。未知信息按公开地图总量和已知线索估计，不读取真实内容；相同评分按稳定命令排序，若使用随机须独立AI RNG（不改变游戏RNG）。选择强化、部署、选秀均有合法策略。最多每轮执行32条命令以防BUG，超过时主动End并记录。AI只在轮到它时运行，不阻塞UI；每次只提交一个动作。未来可替换为ISMCTS，不属于原型验收。

## 15. 存档、回放与统计

存档JSON包含 schemaVersion、rulesetHash、完整GameState、RNG状态及所有计数、pendingChoice、动作历史。仅在事务边界保存（PendingChoice也可存）；原子写临时文件再替换。加载校验版本、hash和基本不变量，错误给用户提示不覆盖现有档。规则版本不匹配拒绝加载，不做隐式迁移。回放包含seed、rulesetHash、选秀/部署命令、所有已接受命令和每事务状态hash；从初始状态重新执行并逐步验证hash。hash用稳定序列化（字段顺序固定、集合排序、UTF8、SHA256），排除显示时间/动画。对局结束才允许全知回放；玩家视角回放复用投影。统计：轮数、动作数、各类AP消耗、探索收益、唤醒数量、进化/辉石次数、伤害、击杀、强化选择、CP、RP和胜利路线。

## 16. 测试及验收矩阵

使用 Unity Test Framework EditMode 规则单测与 PlayMode UI 测试；纯核心可另建 .NET 测试项目（不要求额外包）。至少以下测试，不得只写伪测试。每条 assert 精确状态/费用/事件，而不是只检查无异常。

|ID|验收场景|预期|
|---|---|---|
|T01|固定seed初始化两次|相同棋盘、选秀、牌库、hash|
|T02|蛇形选秀12次|每方6只、无重复，暗牌不泄漏|
|T03|1000个seed合法部署|单位不重叠、资源数量正确、起点保障|
|T04|6 AP下同单位移动/侦察/探索|费用1/1/2，剩2，交替行动正确|
|T05|AP不足或过期revision|拒绝，state及RNG不变|
|T06|一方End|对方继续，结束者不能再行动|
|T07|移动路径穿墙/水/单位|普通禁止，飞行合法范围正确|
|T08|已知空路出现隐藏敌人|停在前格、扣费、揭示碰撞|
|T09|相同线索不同内容|未探索前投影/预览/合法命令相同|
|T10|探索己方休眠|激活EP2，探索者XP/RP+1|
|T11|探索敌方休眠|保持休眠，非对称情报，不掉血|
|T12|强袭雷电球|攻击者固定3伤，陷阱移除，敌方日志无身份|
|T13|强袭己方/空/资源/裂隙|分别无伤/清理/破坏/保留，费用一致|
|T14|皮卡丘电击杰尼龟|伤害3，距离2无反击|
|T15|休眠杰尼龟受击|中性伤害2，唤醒，本次无反击|
|T16|地面免疫电、双属性抵抗|免疫0，属性修正正确|
|T17|护甲高于伤害|最低1，守住例外0|
|T18|护盾/守住/状态|正确扣护盾，守住不附加异常|
|T19|近战反击及拦截|EP和次数正确，无递归|
|T20|AOE多个敌方及陷阱|目标顺序稳定，不伤友军，完整结算|
|T21|状态刷新、免控|不重复叠加，正确解除|
|T22|满手抽卡/探索道具|不丢牌，地图道具保留|
|T23|两阶段进化及辉石解除|XP、碎片、AP、槽位、HP正确；解除当轮禁止进化|
|T24|进化分支与专精|伊布三路线属性/移动正确，专精一次|
|T25|强化第2/5/8轮及裂隙|候选不重复，额外仅一次，双方秘密选择|
|T26|共同进退及第六感|奖励/免费次数/疲劳/上限正确|
|T27|融合距离与次数|距离5不触发，4触发一次，无递归|
|T28|雨天、潮湿、电传导|天气替换，清火，连锁最多一次|
|T29|遗迹占领及争议|离开/敌人相邻立即清除，CP正确|
|T30|第10轮王牌宣言|第11轮末胜；中途移开即取消|
|T31|团队、霸权、压制|各路线独立达到阈值并正确结算|
|T32|全灭及双方同时全灭|立即胜/平局，休眠存活不算全灭|
|T33|第12轮无提前胜|VP及两级平分规则正确|
|T34|存档/读取/回放|各事务hash一致，包含待选择状态|
|T35|热座交接|前一方手牌/情报/隐藏格不可见|
|T36|AI完整对局|100局无非法命令死循环，12轮内终局|
|T37|预知未来|移出原格落空，施法者死亡仍结算|
|T38|紧急唤醒|零激活且有休眠时合法，仅一次|
|T39|所有数据定义加载|完整技能、卡牌、强化、融合均能执行；无孤儿引用|
|T40|UI主流程|主菜单→选秀→部署→战斗→结算，无需开发者操作|

额外不变量每次事务后断言：HP/EP合法、AP≥0、手牌≤6、单位唯一位置、休眠/激活互斥、死单位无占位、资源不重叠、有效先手、状态时长正、声明有效或取消、无未知信息进入投影。Debug版可开启严格断言。

性能目标（待测）：核心单行动≤20ms（普通桌面CPU，非硬性平台保证），AI单次决策≤200ms，UI操作不因规则计算明显卡顿。批量1000局用于统计先手胜率、路线占比、激活数量和对局长度，不将平衡目标视为已验证结果。无头批处理可输出CSV。

## 17. 实施阶段与 Definition of Done

M1：核心类型、JSON数据、随机、选秀部署、状态机、基础移动与隐藏投影；通过T01–T11。
M2：遭遇、技能、战斗、反应、状态、天气；通过T12–T21及T28/T37。
M3：完整卡牌、进化、强化、融合及胜利；通过T22–T33/T38–T39。
M4：Unity完整UI、热座/AI、存档回放；通过T34–T36/T40。
M5：完整构建、100局AI smoke test、性能与平衡统计、文档。正式交付应有可运行项目（或已有工程内完成改动）、可打开的Bootstrap场景、所有配置、自动化测试、README、CHANGELOG、测试报告。Windows构建若环境支持则输出可执行文件；环境不支持则提供可复现构建步骤。

参考批处理命令（将 UNITY_PATH 和项目路径替换为本机实际路径）：

```powershell
& $env:UNITY_PATH -batchmode -nographics -projectPath $PWD -runTests -testPlatform EditMode -testResults TestResults-Edit.xml -logFile EditMode.log
& $env:UNITY_PATH -batchmode -projectPath $PWD -runTests -testPlatform PlayMode -testResults TestResults-Play.xml -logFile PlayMode.log
```

不要加会导致测试提前退出的 `-quit`；若已有 CI 流程沿用其调用方式。最终报告必须明确真实编译/测试状态、失败用例及未完成项。此规范本身是设计交付，不代表已经开发或运行 Unity 项目。

## 18. 建议直接给 Agent 的启动指令

> 阅读 RULEBOOK.md 和 DEVELOPMENT_SPEC.md，按 V2.1 实现完整标准原型。先检查当前 Unity 工程，再建立需求追踪表和纯C#规则核心。按 M1–M5 顺序完成并实际运行可用测试。规则书所有数值须录入数据文件，规格书明确的边界处理必须实现。不可只做静态UI或只写开发计划，不可把未完成的功能标为完成。优先保证一局从选秀到结算完整可玩；不引入未规定的正作机制。最终提交工程、启动指南、测试报告和未解决事项。
