"""行动执行器：ActionKind → 执行函数，签名统一 ``(ctx, action, validation) -> None``。

命令被校验器接受后才到这里；费用由引擎按 ``validation.cost`` 扣除。
执行函数只做规则结算、发 GameEvent；不知道界面的存在。
尚未实现的行动不注册——引擎对未注册的种类返回 NOT_IMPLEMENTED。
"""

from typing import Callable, Dict, List

from ..actions import GameAction, ValidationResult
from ..constants import neighbors
from ..enums import ActionKind, ContentKind, UnitLife
from ..events import Ev
from ..model_game import DeploySubmission, GameState
from ..model_units import UnitState
from ..systems import augments, cards, combat, growth, intel, stability, visibility
from .context import RuleContext
from .setup import apply_draft_pick
from .setup_layout import finish_deploy

Handler = Callable[[RuleContext, GameAction, ValidationResult], None]
HANDLERS = {}  # type: Dict[ActionKind, Handler]

#: 单位每进入一格就会调用的钩子（警戒、火焰等在 M2 注册）；返回 True 表示停止余下移动
MOVE_HOOKS = []  # type: List[Callable[[RuleContext, UnitState, int], bool]]


def register(kind: ActionKind) -> Callable[[Handler], Handler]:
    def wrap(func: Handler) -> Handler:
        HANDLERS[kind] = func
        return func
    return wrap


def place_unit(state: GameState, unit: UnitState, tile: int) -> None:
    """把激活单位移到 tile（不经过任何结算）。"""
    if unit.position is not None:
        state.tiles[unit.position].occupant_id = None
    unit.position = tile
    state.tiles[tile].occupant_id = unit.id


def awaken(ctx: RuleContext, unit: UnitState) -> None:
    """唤醒：激活、EP=初始值、成为占据者。"""
    state = ctx.state
    tile = unit.position
    assert tile is not None
    state.tiles[tile].clear_content()
    state.tiles[tile].occupant_id = unit.id
    unit.life = UnitLife.ACTIVE
    unit.located = True
    unit.ep = min(int(ctx.registry.ruleset.ep_initial), unit.max_ep)
    state.players[unit.owner].stats.awakens += 1
    ctx.emit(Ev.UNIT_AWAKENED, unit_id=unit.id, tile=tile, owner=unit.owner)
    stability.settle(ctx)                           # 新激活的单位可能使相邻遗迹进入争议


@register(ActionKind.DRAFT_PICK)
def _draft_pick(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    apply_draft_pick(ctx.state, ctx.registry, ctx.actor, int(action.payload["slot"]))


@register(ActionKind.DEPLOY)
def _deploy(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    state = ctx.state
    state.deploy.submissions[ctx.actor] = DeploySubmission(
        initial_unit_id=int(state.deploy.initial_unit_ids[ctx.actor]),  # type: ignore[arg-type]
        initial_tile=int(action.payload["initial_tile"]),
        ambush_unit_id=int(action.payload["ambush_unit_id"]),
        ambush_tile=int(action.payload["ambush_tile"]),
    )
    if all(sub is not None for sub in state.deploy.submissions):
        finish_deploy(state, ctx.registry)
        ctx.emit(Ev.PHASE_CHANGED, phase=state.phase.name, reason="deploy_complete")


@register(ActionKind.MOVE)
def _move(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    _move_along(ctx, action)
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    unit.movement_bonus = 0
    unit.last_active_move_action = ctx.action_id
    unit.exposed = False


def _move_along(ctx: RuleContext, action: GameAction) -> None:
    """沿路径移动。撞上玩家事先不知道的单位时停在前一格并揭示双方身份。"""
    state = ctx.state
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    vision = int(ctx.registry.ruleset.vision_range)
    ctx.source_unit_id = unit.id
    travelled = []  # type: List[int]
    for step in action.path:
        blocker = state.unit_at(step)
        if blocker is not None:               # 校验时玩家并不知道它在那里
            # 碰撞双方的身份对双方揭示：每个人只给"对方拥有的单位"建档
            for viewer in range(len(state.players)):
                for seen in (blocker, unit):
                    if seen.owner != viewer:
                        intel.reveal_identity(state, viewer, seen)
                        record = state.players[viewer].unit_intel[seen.id]
                        record.last_position = seen.position
                        record.current_visible = visibility.can_see(state, viewer, seen, vision)
            ctx.emit(Ev.COLLISION_REVEALED, unit_id=unit.id, blocked_by=blocker.id,
                     tile=step, stopped_at=unit.position)
            break
        place_unit(state, unit, step)
        stability.settle(ctx)                       # 离开遗迹即失去控制；可能使宣言失效
        if state.tiles[step].content_kind == ContentKind.EMPTY:
            # 玩家确知为空才可能走进来；踏上之后这个空格就公开清理
            state.tiles[step].clear_content(unit.owner)
            augments.note_void_cleared(ctx, ctx.player())   # 空无之中：这样清理的空格同样计数
        travelled.append(step)
        if any(hook(ctx, unit, step) for hook in MOVE_HOOKS) or unit.is_defeated:
            break
    if unit.is_defeated:
        return                                   # 途中被击倒：击倒事件已经说明了结果，没有"移动到"
    ctx.emit(Ev.MOVED, unit_id=unit.id, path=travelled, destination=unit.position)


@register(ActionKind.MOVE_EXPLORE)
def _move_explore(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    _move(ctx, action, _v)
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    target = action.target_tile  # type: Optional[int]
    if (not unit.is_defeated and target is not None and unit.position is not None
            and target in neighbors(unit.position)):
        explore_tile(ctx, unit, target)
    else:
        ctx.emit(Ev.MOVE_STOPPED, unit_id=unit.id, reason="explore_target_no_longer_adjacent")


@register(ActionKind.SCOUT)
def _scout(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    state = ctx.state
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    tile = action.target_tile
    assert tile is not None
    ctx.source_unit_id = unit.id
    ctx.emit(Ev.SCOUTED, unit_id=unit.id, **intel.scout_tile(state, ctx.actor, tile))


def explore_tile(ctx: RuleContext, unit: UnitState, tile: int) -> None:
    """探索一个相邻的未清理格（规则书 §4.1）。"""
    from .explore import explore_tile as _impl  # 延迟导入：explore 需要用到本模块的 awaken
    _impl(ctx, unit, tile)


@register(ActionKind.EXPLORE)
def _explore(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    explore_tile(ctx, unit, int(action.target_tile))  # type: ignore[arg-type]


@register(ActionKind.AWAKEN)
def _awaken(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    state = ctx.state
    unit = state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    target = int(action.target_tile)  # type: ignore[arg-type]
    partner = state.units[state.tiles[target].content_payload]  # type: ignore[index]
    awaken(ctx, partner)
    growth.note_partner_found(ctx, unit, partner)


@register(ActionKind.BASIC_ATTACK)
def _basic_attack(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    combat.basic_attack(ctx, action)


@register(ActionKind.SKILL)
def _skill(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    combat.cast_skill(ctx, action)


@register(ActionKind.DRAW)
def _draw(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    cards.draw_cards(ctx, ctx.actor, 1, reason="draw")


@register(ActionKind.CHARGE)
def _charge(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    ctx.source_unit_id = unit.id
    before = unit.ep
    unit.ep = min(unit.max_ep, unit.ep + int(ctx.registry.ruleset.ep_charge))
    ctx.emit(Ev.EP_RESTORED, unit_id=unit.id, amount=unit.ep - before, reason="charge")


@register(ActionKind.GUARD)
def _guard(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    """警戒：预设相邻的反应区（本轮内第一个走进四邻的敌人会遭到一次普通反击）。
    这条命令自己的"红方：警戒"事件由引擎统一发出（带单位），这里不再另发一条。"""
    unit = ctx.state.units[action.unit_id]  # type: ignore[arg-type]
    unit.vigilance = True


@register(ActionKind.END)
def _end(ctx: RuleContext, action: GameAction, _v: ValidationResult) -> None:
    ctx.player().ended = True
