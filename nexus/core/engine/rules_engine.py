"""引擎门面：事务边界、revision、历史、行动者切换、阶段推进。

``apply`` 是唯一改变状态的入口。流程：
1. 预检（过期命令、阶段）——不改状态
2. 为行动者投影，**只凭投影**校验命令；被拒绝则状态与 RNG 分毫未动
3. 深拷贝一份备份，在真值上执行：付费 → 执行器 → 收尾 → 不变量 → 提交
   收尾依次是：战斗惯性的待选择 → 控制与宣言重算 → 视野重算 → 全灭检查
4. 自动执行瞬态阶段（ROUND_START / ROUND_END），各自是独立事务
5. 把本次产生的 GameEvent 按观看者过滤成 ViewerEvent 返回

任何异常都会把状态恢复到备份，于是不存在"半截事务"。
"""

from typing import Any, Dict, List, Optional

from ..actions import (
    ActionKind, ActionResult, CommandOption, Cost, GameAction, ValidationResult)
from ..data.registry import DataRegistry
from ..enums import Phase
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState, HistoryEntry, LogEntry
from . import setup
from .candidates import legal_commands, legal_options
from .context import RuleContext, RuleError, RuleOverflow
from .handlers import HANDLERS
from .invariants import check as check_invariants
from .projection import build_view
from .render import render_events
from .round_system import end_round, start_round
from .serialization import clone, state_hash
from .setup import SetupError
from .spectator import build_spectator_view
from .validator import validate
from .wiring import install as _install_hooks
from ..systems import augments, endgame, stability, visibility

_install_hooks()   # 把各子系统挂到引擎钩子上（导入本模块即完成一次）

ACTION_NAMES = {
    ActionKind.DRAFT_PICK: "选秀", ActionKind.DEPLOY: "部署", ActionKind.MOVE: "移动",
    ActionKind.SCOUT: "侦察", ActionKind.EXPLORE: "探索", ActionKind.MOVE_EXPLORE: "移动探索",
    ActionKind.AWAKEN: "唤醒", ActionKind.EMERGENCY_WAKE: "紧急唤醒", ActionKind.BASIC_ATTACK: "强袭",
    ActionKind.SKILL: "技能", ActionKind.DRAW: "抽卡", ActionKind.PLAY_CARD: "使用卡牌",
    ActionKind.LEARN: "学习技能", ActionKind.CHARGE: "蓄力", ActionKind.EVOLVE: "进化",
    ActionKind.UNEQUIP_EVIOLITE: "解除辉石", ActionKind.SPECIALIZE: "专精", ActionKind.CLAIM: "遗迹共鸣",
    ActionKind.GUARD: "警戒", ActionKind.DISCARD_FOR_ENERGY: "弃牌转换", ActionKind.LINK: "建立融合链接",
    ActionKind.DECLARE: "胜利宣言", ActionKind.END: "结束轮次", ActionKind.CHOOSE: "做出选择",
}
PLAYER_NAMES = ("蓝方", "红方")
_AUTO_PHASES = (Phase.ROUND_START, Phase.ROUND_END)


class RulesEngine(object):
    MAX_AUTO_TRANSACTIONS = 64   # 自动阶段的安全上限（12 轮远用不到）

    def __init__(self, registry: DataRegistry, state: GameState) -> None:
        self.registry = registry
        self.state = state
        self.last_events = []  # type: List[GameEvent]   # 最近一次 apply 产生的真值事件
        self.last_before = [dict() for _ in state.players]   # 那次 apply 之前的可见性快照

    @classmethod
    def new_game(cls, registry: DataRegistry, seed: int = 0,
                 options: Optional[Dict[str, Any]] = None) -> "RulesEngine":
        """开一局。``options`` 是建局时定下、之后不再改动的对局选项：
        ``{"intercept_enabled": [蓝, 红]}``——自动拦截是玩家规则设置，它参与状态哈希，
        所以只能在这里设定，并随存档与回放一起保存。"""
        state = setup.new_state(registry, seed)
        intercept = (options or {}).get("intercept_enabled")
        if intercept is not None:
            flags = [bool(flag) for flag in intercept]
            if len(flags) != len(state.players):
                raise ValueError("intercept_enabled 需要每个玩家一项")
            state.intercept_enabled = flags
        return cls(registry, state)

    # ------------------------------------------------------------------ 只读
    def view_for(self, player: int) -> Dict[str, Any]:
        return build_view(self.state, self.registry, player)

    def spectator_view(self) -> Dict[str, Any]:
        """全知视图（双方的全部真值）。只在对局结束后提供；回放里的全知视角由回放服务在
        校验完终局之后直接调用 ``spectator.build_spectator_view``。"""
        if self.state.phase != Phase.FINISHED:
            raise RuntimeError("对局尚未结束：不提供全知视图")
        return build_spectator_view(self.state, self.registry)

    def options(self) -> Dict[str, Any]:
        """本局的对局选项（建局时设定，随存档与回放保存）。"""
        return {"intercept_enabled": [bool(flag) for flag in self.state.intercept_enabled]}

    def legal_commands(self, player: int) -> List[GameAction]:
        return legal_commands(self.view_for(player), self.registry)

    def command_options(self, player: int) -> List[CommandOption]:
        """合法命令及其费用（界面列按钮、AI 打分用）。"""
        return legal_options(self.view_for(player), self.registry)

    def validate_action(self, action: GameAction) -> ValidationResult:
        view = build_view(self.state, self.registry, action.actor_player)
        return validate(view, self.registry, action)

    def preview(self, player: int, action: GameAction) -> Dict[str, Any]:
        """给界面/AI 的预览：是否合法、费用、已知信息。不改变状态、不消耗 RNG。"""
        result = self.validate_action(action)
        cost = result.cost or Cost()
        return {"accepted": result.accepted, "error_code": result.error_code,
                "ap": cost.ap, "ep": cost.ep, "is_free": cost.is_free,
                "fatigue_ap": cost.fatigue_ap, "notes": list(cost.notes), "preview": dict(result.preview)}

    def state_hash(self) -> str:
        return state_hash(self.state)

    # ------------------------------------------------------------------ 写
    def apply(self, action: GameAction) -> ActionResult:
        state = self.state
        if state.phase == Phase.FINISHED:
            return ActionResult.rejected("WRONG_PHASE", state.revision)
        if action.actor_player not in range(len(state.players)):
            return ActionResult.rejected("MALFORMED_ACTION", state.revision)
        if action.expected_revision != state.revision:
            return ActionResult.rejected("STALE_REVISION", state.revision)
        view = build_view(state, self.registry, action.actor_player)
        result = validate(view, self.registry, action)
        if not result.accepted:
            return ActionResult.rejected(result.error_code or "MALFORMED_ACTION", state.revision)
        if action.kind not in HANDLERS:
            return ActionResult.rejected("NOT_IMPLEMENTED", state.revision)

        before = visibility.snapshot(state)
        self.last_events = []
        backup = clone(state)
        try:
            self._transaction(action.actor_player, action, result)
            self._run_automatic()
        except RuleOverflow:
            self.state = backup
            return ActionResult.rejected("RULE_EXCEPTION", backup.revision)
        except RuleError as exc:
            self.state = backup
            return ActionResult.rejected(exc.code, backup.revision)
        except SetupError:
            backup.rng = clone(self.state.rng)   # 重试时用新的随机序列，否则会永远失败
            self.state = backup
            return ActionResult.rejected("SETUP_FAILED", backup.revision)
        except Exception:
            self.state = backup
            raise
        self.last_before = before
        events = render_events(self.state, self.registry, action.actor_player, before, self.last_events)
        return ActionResult(True, revision=self.state.revision, events=events,
                            next_phase=self.state.phase, next_actor=self.state.active_player,
                            state_hash=state_hash(self.state))

    def events_for(self, player: int) -> List[ViewerEvent]:
        """最近一次 apply 的事件在**某个观看者**眼里的样子（热座下每个玩家各取一份）。"""
        return render_events(self.state, self.registry, player, self.last_before, self.last_events)

    # ------------------------------------------------------------------ 事务
    def _transaction(self, actor: int, action: Optional[GameAction],
                     validation: Optional[ValidationResult]) -> None:
        """执行一个事务并提交：付费 → 执行 → 收尾 → 不变量 → 记录 → 推进。"""
        state = self.state
        phase_before = state.phase
        state.action_id += 1
        kind_name = action.kind.name if action is not None else "SYSTEM"
        ctx = RuleContext(state, self.registry, actor, state.action_id, kind_name)
        if action is not None:
            cost = (validation.cost if validation is not None else None) or Cost()
            self._pay(actor, action, cost)
            ctx.emit(Ev.ACTION_STARTED, action=kind_name,
                     label=ACTION_NAMES.get(action.kind, kind_name), unit_id=action.unit_id)
            HANDLERS[action.kind](ctx, action, validation)  # type: ignore[arg-type]
            augments.after_command(ctx, cost.counts_fatigue, action.unit_id)   # 共同进退：行动完成后发放
        elif state.phase == Phase.ROUND_START:
            start_round(ctx)
        elif state.phase == Phase.ROUND_END:
            end_round(ctx)
        else:
            raise RuleError("RULE_EXCEPTION", "没有可执行的自动步骤：%s" % state.phase.name)
        self._after(ctx)
        check_invariants(state, self.registry)
        state.revision += 1
        self.last_events.extend(ctx.events)
        state.history.append(HistoryEntry(
            revision=state.revision, action_id=state.action_id,
            actor=actor if action is not None else None, kind=kind_name,
            action=action.to_dict() if action is not None else None, hash=""))
        state.log.append(LogEntry(state.revision, state.round,
                                  self._public_text(actor, action, phase_before)))
        if action is not None:
            self._advance(actor, phase_before)
        state.history[-1].hash = state_hash(state)   # 切换行动者也是这次事务的一部分：哈希在它之后算

    def _pay(self, actor: int, action: GameAction, cost: Cost) -> None:
        state = self.state
        player = state.players[actor]
        player.ap -= cost.ap
        player.stats.commands += 1
        player.stats.note(action.kind.name)
        if cost.ap:
            key = action.kind.name
            player.stats.ap_spent[key] = int(player.stats.ap_spent.get(key, 0)) + cost.ap
        if cost.is_free:
            player.free_action_used = True
        if action.kind == ActionKind.SCOUT and cost.is_free:
            player.augment_state["sixth_sense"] = 1
        if action.kind in (ActionKind.MOVE, ActionKind.MOVE_EXPLORE) and player.has_augment("nimble_steps"):
            player.augment_state["nimble_steps"] = 1      # 本轮首次移动即享受加成
        unit = state.units[action.unit_id] if action.unit_id is not None else None
        if unit is not None and cost.counts_fatigue:
            unit.active_action_count += 1
        if unit is not None and cost.ep:
            unit.ep -= cost.ep
        for name in cost.ep_discounts:
            player.augment_state[name] = 1

    def _after(self, ctx: RuleContext) -> None:
        """每个事务的收尾。顺序固定：待选择 → 控制与宣言 → 视野 → 全灭 → 阶段。"""
        state = self.state
        augments.open_momentum(ctx, ctx.momentum_unit_id)   # 战斗惯性：击倒者仍存活 → 交给玩家选移到哪一格
        stability.settle(ctx)                       # 不再稳定的控制被清除，失效的宣言被取消
        visibility.recompute_all(state, self.registry.ruleset.vision_range)
        if state.phase != Phase.FINISHED:
            endgame.check_annihilation(ctx)         # 对方全部单位被击倒：立即终局，不需要宣言
        if state.phase == Phase.ACTION and state.pending_choice is not None:
            state.phase = Phase.PENDING_CHOICE      # 裂隙强化、免费移动：等决策者提交 CHOOSE
            state.active_player = state.pending_choice.decider

    def _public_text(self, actor: int, action: Optional[GameAction], phase_before: Phase) -> str:
        state = self.state
        if action is None:
            return "第 %d 轮开始" % state.round if phase_before == Phase.ROUND_START else "第 %d 轮结束" % state.round
        return "第 %d 轮 %s：%s" % (state.round, PLAYER_NAMES[actor], ACTION_NAMES.get(action.kind, action.kind.name))

    def _advance(self, actor: int, phase_before: Phase) -> None:
        """决定谁接下来行动。

        - 选秀 / 部署：各自规则
        - 强化选择：由 augments.record_choice 设定下一个该选的人；双方选完后已回到行动阶段，
          先手方先行——所以本函数不再改动
        - 待选择尚未解决（只可能是执行器之外的异常路径）：行动者不切换
        - 行动阶段：交给未结束的另一方；双方都结束则进入轮末
        """
        state = self.state
        if state.phase == Phase.DRAFT:
            state.active_player = state.draft.current_player(list(self.registry.ruleset.draft_order)) or 0
        elif state.phase == Phase.DEPLOY:
            other = 1 - actor
            state.active_player = other if state.deploy.submissions[other] is None else actor
        elif phase_before == Phase.AUGMENT_CHOICE:
            return
        elif state.phase == Phase.PENDING_CHOICE:
            return
        else:
            if state.pending_choice is not None:
                state.phase = Phase.PENDING_CHOICE
                return
            other = 1 - actor
            if not state.players[other].ended:
                state.active_player = other
            if all(player.ended for player in state.players):
                state.phase = Phase.ROUND_END

    def _run_automatic(self) -> None:
        """执行瞬态阶段（轮始/轮末），每个都是独立事务。"""
        guard = 0
        while self.state.phase in _AUTO_PHASES:
            guard += 1
            if guard > self.MAX_AUTO_TRANSACTIONS:
                raise RuleError("RULE_EXCEPTION", "自动阶段循环过多")
            backup = clone(self.state)
            try:
                self._transaction(self.state.active_player, None, None)
            except RuleError:
                self.state = backup
                raise
