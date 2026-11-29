"""RuleAgent：规则 AI。

决策流程（设计 07 §1.2）：
1. 候选就是引擎给出的全部合法命令（界面用同一份），不另行剪枝
2. 逐条打分（``evaluator``）：基于已知信息的一层估计——伤害用 ``forecast`` 对已揭示目标的估计，
   未知内容按公开数量与已知线索估期望；优先级靠量级体现：完成宣言 1000 > 反制敌方宣言 500 >
   脱离致命威胁 200 > 击倒 80 > ……
3. 取分最高的一条；平分按命令的稳定键取第一条
4. 没有任何一条的分数大于 0（END 恒为 0）时，AP 已经没有"划算"的用法——但 AP 不跨轮保存，
   所以只要还有付得起、局面价值为正的命令（典型是疲劳后 2 AP 的探索），就挑价值最高的做；
   连这样的命令也没有才结束轮次

不用 random，不读 GameState，同一份投影永远给出同一个决定。
"""

from typing import List, Optional, Tuple

from ..core.actions import CommandOption, GameAction
from ..core.enums import ActionKind, Phase
from . import evaluator, phases
from .base import AgentContext, IGameAgent
from .knowledge import Board
from .weights import Weights


class RuleAgent(IGameAgent):
    def __init__(self, weights: Optional[Weights] = None) -> None:
        self.weights = weights if weights is not None else Weights.load()

    def decide(self, context: AgentContext) -> GameAction:
        options = context.options
        if not options:
            raise RuntimeError("轮到 AI 行动，却没有合法命令")
        phase = Phase[context.phase]
        if phase == Phase.DRAFT:
            return phases.draft_pick(context, self.weights)
        if phase == Phase.DEPLOY:
            return phases.deploy_pick(context, self.weights)
        if phase in (Phase.AUGMENT_CHOICE, Phase.PENDING_CHOICE):
            return phases.choose(context, self.weights)
        if phase != Phase.ACTION:
            raise RuntimeError("AI 在这个阶段不该行动：%s" % context.phase)
        return self.best_action(context)

    def ranked(self, context: AgentContext) -> List[Tuple[int, CommandOption]]:
        """行动阶段全部合法命令的分数，从高到低（界面"提示"与测试用）。"""
        return self._ranked(Board(context, self.weights), context.options)

    @staticmethod
    def _ranked(board: Board, options: List[CommandOption]) -> List[Tuple[int, CommandOption]]:
        scored = [(evaluator.score_option(board, option), option) for option in options]
        scored.sort(key=lambda item: (-item[0], item[1].action.sort_key()))
        return scored

    def best_action(self, context: AgentContext) -> GameAction:
        """行动阶段：取分数最高且大于 0 的命令；都不大于 0 时看还有没有价值为正的命令；没有才结束轮次。"""
        board = Board(context, self.weights)
        ranked = self._ranked(board, context.options)
        if ranked[0][0] > 0:
            return ranked[0][1].action
        spare = []  # type: List[Tuple[float, CommandOption]]
        for _score, option in ranked:
            if option.action.kind != ActionKind.END:
                value = evaluator.value_option(board, option)
                if value > 0.0:
                    spare.append((value, option))
        if spare:
            spare.sort(key=lambda item: (-item[0], item[1].action.sort_key()))
            return spare[0][1].action
        for _score, option in ranked:
            if option.action.kind == ActionKind.END:
                return option.action
        return ranked[-1][1].action
