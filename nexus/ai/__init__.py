"""规则 AI：只凭"该玩家自己的投影 + 公开定义"做决定的对手。

- ``base``       输入（AgentContext）与接口（IGameAgent）
- ``weights``    ``ai_weights.json`` 的读取与校验
- ``knowledge`` 由投影推出的局面理解：威胁、步数、暗格内容的先验、每个单位的目标
- ``evaluator``  给一条合法命令打分；``score_map`` / ``score_combat`` / ``score_support`` 分管各类行动
- ``phases``     选秀、部署、强化 / 裂隙 / 战斗惯性的选择
- ``rule_agent`` RuleAgent：按阶段分发，取得分最高的合法命令（平分按稳定键）

约束：不读 GameState、不用 random、不消耗游戏 RNG。同一份投影永远给出同一个决定。
"""
