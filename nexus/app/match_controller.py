"""对局控制器（不依赖 Qt）：驱动阶段、向 AI 要命令、决定"现在该给谁看什么"。

它是唯一同时接触真值（RulesEngine）与投影（PlayerView）的运行时层：
- 界面只从这里拿 ``view()``（当前观看者自己的投影）、待播报的事件、合法命令；只往 ``submit`` 送命令
- AI 只从这里拿 ``AgentContext``（投影 + 公开定义 + 合法命令）
- 交接遮罩期间（HANDOFF）没有观看者：``view()`` 为 None，事件已清空，界面必须清屏

状态：
    IDLE        还没有对局
    ACTING      轮到当前观看者（人类）行动
    PRESENTING  正在向当前观看者播报一批事件（动画 / 日志）；期间不接受命令
    HANDOFF     等确认交接："请把设备交给 X"
    AI_TURN     轮到 AI：等 ``ai_step`` 来要下一条命令
    FINISHED    对局结束

每条被接受的命令之后，控制器按观看者排好"要播报的事件"：行动者先；热座（两位都是人）下另一位也要看
自己眼里的那一份，除非开了快速交接。排到谁，先确认他面前没有别人的数据（必要时经过交接遮罩），再播报。
人机模式只有一位人类：他始终是观看者，连 AI 行动时也看着自己的投影，不需要交接。
AI 对 AI（观战）没有人类玩家：观众可以指定坐在哪一方的位置上看（``audience``），看到的仍然是
那一方**自己的投影**（含他的手牌与情报），不是全知视图；全知视图只在对局结束后才有。
"""

import dataclasses
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..ai.base import AgentContext, IGameAgent
from ..core.actions import ActionKind, ActionResult, CommandOption, GameAction
from ..core.data.registry import DataRegistry
from ..core.engine.rules_engine import RulesEngine
from ..core.engine.spectator import build_spectator_view
from ..core.enums import Phase
from ..core.events import ViewerEvent


class ControllerState(object):
    IDLE = "IDLE"
    ACTING = "ACTING"
    PRESENTING = "PRESENTING"
    HANDOFF = "HANDOFF"
    AI_TURN = "AI_TURN"
    FINISHED = "FINISHED"


@dataclasses.dataclass
class CommandRecord(object):
    """一条被接受的命令的对局统计（谁、哪一轮、什么行动、是不是 AI）。"""
    revision: int
    round: int
    actor: int
    kind: str
    ai: bool


#: (观看者, 要播报的事件, 要向本人私下揭示的"刚选中的暗牌"；没有就是 None)
_Presentation = Tuple[int, List[ViewerEvent], Optional[Dict[str, Any]]]


class MatchController(object):
    def __init__(self, registry: DataRegistry, agent_factory: Callable[[], IGameAgent],
                 fast_handoff: bool = False, developer: bool = False) -> None:
        self.registry = registry
        self.agent_factory = agent_factory
        self.fast_handoff = fast_handoff
        self.developer = developer            # 开发菜单打开时才提供全图调试（见 ``debug_view``）
        self.command_cap = int(registry.ruleset.ai_max_commands)
        self.engine = None  # type: Optional[RulesEngine]
        self.agents = {}  # type: Dict[int, IGameAgent]
        self.state = ControllerState.IDLE
        self.viewer = None  # type: Optional[int]
        self.handoff_to = None  # type: Optional[int]
        self.handoff_reveal = False       # 这次交接之后要向本人揭示刚选中的暗牌
        self.reveal = None  # type: Optional[Dict[str, Any]]
        self.events = []  # type: List[ViewerEvent]
        self.records = []  # type: List[CommandRecord]
        self.illegal_attempts = 0          # AI 给出的不合法命令数
        self.capped_commands = 0           # 因超过每轮命令上限而被换成 END 的次数
        self._presentations = []  # type: List[_Presentation]
        self._cleared = None  # type: Optional[int]   # 刚确认过交接、可以开始观看的玩家
        self._ai_round = -1
        self._ai_commands = [0, 0]
        self._view_cache = None  # type: Optional[Tuple[int, int, Dict[str, Any]]]
        self._options_cache = None  # type: Optional[Tuple[int, int, List[CommandOption]]]
        self.audience = None  # type: Optional[int]   # AI 对 AI 时观众坐在哪一方的位置上看；没有观众为 None

    # ------------------------------------------------------------------ 开局 / 接手
    def new_game(self, seed: int = 0, ai_players=(), intercept_enabled=None, audience: Optional[int] = None) -> None:
        """开一局。``ai_players``：由 AI 执掌的玩家；其余是人类。``intercept_enabled``：双方的自动拦截设置。
        ``audience``：AI 对 AI 时观众坐在哪一方（0 / 1）的位置上看。"""
        options = None if intercept_enabled is None else {"intercept_enabled": list(intercept_enabled)}
        agents = dict((int(p), self.agent_factory()) for p in ai_players)
        self._attach(RulesEngine.new_game(self.registry, seed, options), agents, audience)

    def attach(self, engine: RulesEngine, ai_players=(), audience: Optional[int] = None) -> None:
        """接手一个已经在进行中的对局（读档之后、测试夹具）。"""
        self._attach(engine, dict((int(p), self.agent_factory()) for p in ai_players), audience)

    def _attach(self, engine: RulesEngine, agents: Dict[int, IGameAgent], audience=None) -> None:
        if audience is not None and len(agents) < len(engine.state.players):
            raise ValueError("只有 AI 对 AI（没有人类玩家）时才有观众席")
        self.engine = engine
        self.agents = agents
        self.audience = None if audience is None else int(audience)
        self.records = []
        self.illegal_attempts = 0
        self.capped_commands = 0
        self._presentations = []
        self._cleared = None
        self._ai_round = -1
        self._ai_commands = [0, 0]
        self._view_cache = None
        self._options_cache = None
        self.handoff_to = None
        self.handoff_reveal = False
        self.reveal = None
        self.events = []
        self.viewer = None
        self._next()

    def close(self) -> None:
        """离开这一局：回到 IDLE，不再持有任何对局状态。"""
        if self.state == ControllerState.IDLE:
            return
        self.engine = None
        self.agents = {}
        self.records = []
        self._presentations = []
        self._cleared = self.handoff_to = None
        self.handoff_reveal = False
        self.reveal = None
        self.events = []
        self.viewer = None
        self.audience = None
        self._view_cache = self._options_cache = None
        self.state = ControllerState.IDLE

    # ------------------------------------------------------------------ 人类：行动与交接
    def submit(self, action: GameAction) -> ActionResult:
        """当前观看者提交一条命令。只在 ACTING 下接受；被拒绝的命令不改变任何状态。"""
        if self.state != ControllerState.ACTING or self.viewer is None:
            raise RuntimeError("现在不接受命令（状态 %s）" % self.state)
        actor = self.viewer
        action.actor_player = actor
        action.expected_revision = self.engine.state.revision
        result = self.engine.apply(action)
        if result.accepted:
            self._after_command(actor, action, result)
        return result

    def presentation_done(self) -> None:
        """界面播报完了当前这批事件。"""
        if self.state != ControllerState.PRESENTING:
            raise RuntimeError("现在没有在播报（状态 %s）" % self.state)
        self._next()

    def confirm_handoff(self) -> None:
        """遮罩上点了"继续"：设备已经交到下一位手里。"""
        if self.state != ControllerState.HANDOFF or self.handoff_to is None:
            raise RuntimeError("现在没有在等交接（状态 %s）" % self.state)
        self._cleared = self.handoff_to
        self.handoff_to = None
        self._next()

    # ------------------------------------------------------------------ AI
    def ai_step(self) -> ActionResult:
        """向当前行动的 AI 要一条命令并执行。只在 AI_TURN 下调用；返回引擎的结果。"""
        engine = self.engine
        if self.state != ControllerState.AI_TURN:
            raise RuntimeError("现在没有轮到 AI（状态 %s）" % self.state)
        player = engine.state.active_player
        agent = self.agents.get(player)
        if agent is None:
            raise RuntimeError("玩家 %d 不是 AI" % player)
        if engine.state.round != self._ai_round:
            self._ai_round, self._ai_commands = engine.state.round, [0, 0]
        view = engine.view_for(player)
        options = engine.command_options(player)
        fallback = self._fallback(options)
        if self._ai_commands[player] >= self.command_cap and engine.state.phase == Phase.ACTION:
            action, capped = fallback, True
        else:
            action, capped = agent.decide(AgentContext(view, self.registry, options)), False
        if action is None or repr(action.to_dict()) not in set(repr(o.action.to_dict()) for o in options):
            self.illegal_attempts += 1             # 不在合法集合里：记下来，替它结束轮次
            action = fallback
        if capped:
            self.capped_commands += 1
        self._ai_commands[player] += 1
        result = engine.apply(action)
        if not result.accepted:                   # 理论上到不了这里：命令来自合法集合
            self.illegal_attempts += 1
            action = fallback
            result = engine.apply(action)
        if result.accepted:
            self._after_command(player, action, result)
        return result

    @staticmethod
    def _fallback(options: List[CommandOption]) -> GameAction:
        """AI 没给出合法命令（或超出上限）时替它交的命令：结束轮次；没有 END 可交时取第一条合法命令。"""
        for option in options:
            if option.action.kind == ActionKind.END:
                return option.action
        return options[0].action

    # ------------------------------------------------------------------ 内部流程
    def _after_command(self, actor: int, action: GameAction, result: ActionResult) -> None:
        engine = self.engine
        state = engine.state
        self.records.append(CommandRecord(state.revision, state.round, actor, action.kind.name,
                                          actor in self.agents))
        hidden_pick = None  # type: Optional[Dict[str, Any]]
        if action.kind == ActionKind.DRAFT_PICK and not state.draft.slots[int(action.payload["slot"])].is_open:
            hidden_pick = self._pick_info(int(action.payload["slot"]))   # 暗牌：身份只告诉选它的人
        humans = self.humans()
        presentations = []  # type: List[_Presentation]
        if actor in humans:
            # 选中暗牌时这一份要先交接，再连同"你选中了…"一起向本人展示
            presentations.append((actor, list(result.events), hidden_pick))
            if not self.fast_handoff:
                presentations.extend((other, engine.events_for(other), None)
                                     for other in humans if other != actor)
        else:
            presentations.extend((other, engine.events_for(other), None) for other in humans + self._audience())
        self._presentations = presentations
        self._next()

    def _next(self) -> None:
        """推进到下一个需要外界介入的状态。"""
        self.events = []
        self.reveal = None
        if self._presentations:
            viewer, events, reveal = self._presentations[0]
            if self._needs_handoff(viewer, reveal):
                self._handoff(viewer, reveal)     # 要播的东西留在队列里，确认交接后再播
                return
            self._presentations.pop(0)
            self._cleared = None
            self.viewer = viewer
            self.events = events
            self.reveal = reveal
            self.state = ControllerState.PRESENTING
            return
        if self.engine.state.phase == Phase.FINISHED:
            self._cleared, self.viewer = None, None
            self.state = ControllerState.FINISHED
            return
        active = self.engine.state.active_player
        if active in self.agents:
            self.state = ControllerState.AI_TURN
            self.viewer = self._sole_human()      # 人机模式：人看着 AI 行动
            if self.viewer is None and not self.humans():
                self.viewer = self.audience       # AI 对 AI：观众坐在 audience 那一侧的位置上看
            return
        if self._needs_handoff(active, None):     # 轮到一位人类：确认轮到他之后再让他行动
            self._handoff(active, None)
            return
        self._cleared = None
        self.viewer = active
        self.state = ControllerState.ACTING

    def _handoff(self, who: int, reveal: Optional[Dict[str, Any]]) -> None:
        """进入交接：屏幕上不能留着任何一方的数据。"""
        self.state = ControllerState.HANDOFF
        self.handoff_to = who
        self.handoff_reveal = reveal is not None
        self.viewer = None

    def _needs_handoff(self, who: int, reveal: Optional[Dict[str, Any]]) -> bool:
        """热座下，只要屏幕上现在是别人的数据（或刚交接过、还没人看），就要先出遮罩；
        选中暗牌后的揭示一律先交接。人机模式永远不需要。"""
        hotseat = len(self.humans()) > 1
        return hotseat and self._cleared != who and (reveal is not None or self.viewer != who)

    def _pick_info(self, slot_id: int) -> Dict[str, Any]:
        """一张选秀槽卡的身份。只用在"把本人刚选中的暗牌告诉他"这一处：
        最后一次选秀之后投影里已经没有选秀信息了，所以这里直接读状态，再只发给选它的人。"""
        slot = self.engine.state.draft.slots[slot_id]        # 槽卡的下标就是它的 unit_id
        species = self.registry.species[slot.species_id]
        stats = species.stats
        return {"unit_id": slot.unit_id, "name": species.name, "species_id": species.id,
                "role": species.role.name.lower(), "types": [t.name.lower() for t in species.types],
                "movement": species.movement.name.lower(),
                "stats": {"hp": stats.hp, "atk": stats.atk, "arm": stats.arm, "mov": stats.mov},
                "skills": list(species.skills)}

    # ------------------------------------------------------------------ 给外界的只读信息
    def humans(self) -> List[int]:
        return [p for p in range(len(self.engine.state.players)) if p not in self.agents]

    def _sole_human(self) -> Optional[int]:
        humans = self.humans()
        return humans[0] if len(humans) == 1 else None

    def _audience(self) -> List[int]:
        """要跟着看 AI 行动的观众：只有 AI 对 AI 时才有。"""
        return [self.audience] if self.audience is not None and not self.humans() else []

    def set_audience(self, side: int) -> None:
        """AI 对 AI 时换到另一侧的位置上看。只能在两条 AI 命令之间（AI_TURN）换。"""
        if self.humans() or self.state != ControllerState.AI_TURN:
            raise RuntimeError("现在不能换观战视角（状态 %s）" % self.state)
        self.audience = int(side)
        self.viewer = int(side)

    def view(self) -> Optional[Dict[str, Any]]:
        """当前观看者自己的投影；没有观看者（交接中、AI 对 AI）时为 None。按 revision 缓存。"""
        if self.viewer is None:
            return None
        revision = self.engine.state.revision
        cached = self._view_cache
        if cached is None or cached[0] != self.viewer or cached[1] != revision:
            cached = (self.viewer, revision, self.engine.view_for(self.viewer))
            self._view_cache = cached
        return cached[2]

    def options(self) -> List[CommandOption]:
        """当前观看者现在能提交的合法命令及费用；只有 ACTING 下才非空。"""
        if self.state != ControllerState.ACTING or self.viewer is None:
            return []
        revision = self.engine.state.revision
        cached = self._options_cache
        if cached is None or cached[0] != self.viewer or cached[1] != revision:
            cached = (self.viewer, revision, self.engine.command_options(self.viewer))
            self._options_cache = cached
        return cached[2]

    def context(self) -> AgentContext:
        """当前观看者的决策上下文（界面的"提示"、测试里替人类做决定的脚本 AI 都用它）。"""
        view = self.view()
        if view is None:
            raise RuntimeError("现在没有观看者（状态 %s）" % self.state)
        return AgentContext(view, self.registry, self.options())

    def preview(self, action: GameAction) -> Dict[str, Any]:
        """一条命令的预览（是否合法、费用、已知信息）。不改变状态。"""
        if self.viewer is None:
            raise RuntimeError("现在没有观看者（状态 %s）" % self.state)
        action.actor_player = self.viewer
        action.expected_revision = self.engine.state.revision
        return self.engine.preview(self.viewer, action)

    def spectator_view(self) -> Dict[str, Any]:
        """全知视图：只在对局结束后提供。"""
        if self.state != ControllerState.FINISHED:
            raise RuntimeError("对局尚未结束：不提供全知视图")
        return self.engine.spectator_view()

    def debug_view(self) -> Dict[str, Any]:
        """全图调试（开发菜单，默认关闭）：未结束的对局的全知视图。界面只在本控制器以
        ``developer=True`` 建立时才拿得到；正式对战里这条路是关着的。"""
        if not self.developer:
            raise RuntimeError("全图调试没有打开：它是开发菜单功能，正式对战里不提供")
        return build_spectator_view(self.engine.state, self.registry)

    def settings(self) -> Dict[str, Any]:
        return {"ai_players": sorted(self.agents), "fast_handoff": bool(self.fast_handoff),
                "seed": int(self.engine.state.seed), "audience": self.audience}

    def pump(self, limit: int = 5000) -> None:
        """无界面地推进，直到需要人介入为止（人类要行动，或对局结束 / 还没开局）。
        播报与交接都自动放行。给测试与批量对局用。"""
        for _step in range(limit):
            if self.state == ControllerState.AI_TURN:
                self.ai_step()
            elif self.state == ControllerState.PRESENTING:
                self.presentation_done()
            elif self.state == ControllerState.HANDOFF:
                self.confirm_handoff()
            else:
                return
        raise RuntimeError("对局在 %d 步内没有停下来" % limit)
