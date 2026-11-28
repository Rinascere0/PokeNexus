"""探索结算（规则书 §4.1）。"""

from ..constants import direction_between
from ..enums import ContentKind, IntelLevel
from ..events import Ev
from ..model_units import UnitState
from ..systems import growth, intel
from .context import RuleContext, RuleError
from .handlers import awaken

_DANGER = (ContentKind.VOLTORB, ContentKind.DECOY)


def explore_tile(ctx: RuleContext, unit: UnitState, tile: int) -> None:
    state = ctx.state
    rules = ctx.registry.ruleset
    player = ctx.player()
    content = state.tiles[tile]
    kind = content.content_kind
    base = {"unit_id": unit.id, "tile": tile}

    if kind == ContentKind.NONE:
        # 移动探索的路径本身踏过了目标格（玩家确知它是空格，踏上去即已清理）：无事发生
        ctx.emit(Ev.MOVE_STOPPED, unit_id=unit.id, reason="explore_target_already_cleared")
        return

    if kind == ContentKind.EMPTY:
        content.clear_content()
        player.stats.explores += 1
        if player.has_augment("void_within"):
            player.augment_state["void_within"] = int(player.augment_state.get("void_within", 0)) + 1
        ctx.emit(Ev.EXPLORED, content="empty", cleared=True, **base)
        return

    if kind == ContentKind.DORMANT_UNIT:
        target = state.units[content.content_payload]  # type: ignore[index]
        if target.owner == ctx.actor:
            awaken(ctx, target)
            growth.note_partner_found(ctx, unit, target)
            ctx.emit(Ev.EXPLORED, content="own_dormant", target_unit=target.id, cleared=True, **base)
            return
        # 敌方休眠：仍休眠、无伤害；探索者得 L3；敌方拥有者得知位置与探索者方向、属性/定位
        intel.reveal_identity(state, ctx.actor, target)
        record = intel.get_tile_record(player, tile)
        record.level = IntelLevel.L3
        record.content_kind = ContentKind.DORMANT_UNIT
        record.content_payload = None
        record.unit_token = player.token_by_unit[target.id]
        record.observed_revision = state.revision
        target.located = True
        player.stats.explores += 1
        direction = direction_between(tile, unit.position) if unit.position is not None else None
        ctx.emit(Ev.EXPLORED, content="enemy_dormant", target_unit=target.id, cleared=False,
                 direction=direction, **base)
        return

    if kind == ContentKind.ITEM:
        instance = content.content_payload
        if len(player.hand) < rules.hand_limit:
            player.hand.append(instance)  # type: ignore[arg-type]
            state.map_items.pop(tile, None)
            content.clear_content()
            growth.note_resource(ctx, unit, tile)
            player.stats.explores += 1
            player.stats.items_found += 1
            ctx.emit(Ev.ITEM_GAINED, card_instance=instance, card=state.card_defs[instance], **base)
            ctx.emit(Ev.EXPLORED, content="item", cleared=True, **base)
        else:
            # 手牌已满：道具留在格内，探索者得 L3，之后可再来取
            record = intel.get_tile_record(player, tile)
            record.level = IntelLevel.L3
            record.content_kind = ContentKind.ITEM
            record.content_payload = instance
            record.observed_revision = state.revision
            ctx.emit(Ev.EXPLORED, content="item", cleared=False, kept=True, **base)
        return

    if kind == ContentKind.FRAGMENT:
        player.fragments += 1
        content.clear_content()
        growth.note_resource(ctx, unit, tile)
        player.stats.explores += 1
        player.stats.fragments_found += 1
        ctx.emit(Ev.FRAGMENT_GAINED, amount=1, **base)
        ctx.emit(Ev.EXPLORED, content="fragment", cleared=True, **base)
        return

    if kind in _DANGER:
        record = intel.get_tile_record(player, tile)
        if record.contacted:
            content.clear_content()             # 第二次探索：安全拆除，无奖励
            player.stats.explores += 1
            ctx.emit(Ev.TRAP_DISARMED, **base)
            ctx.emit(Ev.EXPLORED, content="trap_disarmed", cleared=True, **base)
        else:
            record.contacted = True             # 首次接触：识别危险，留在格内
            record.level = max(record.level, IntelLevel.L2)
            record.content_kind = ContentKind.VOLTORB   # 只知"危险"
            record.content_payload = None
            record.observed_revision = state.revision
            record.clue = intel.tile_clue(state, tile)
            ctx.emit(Ev.TRAP_IDENTIFIED, **base)
            ctx.emit(Ev.EXPLORED, content="trap", cleared=False, **base)
        return

    if kind == ContentKind.RIFT:
        raise RuleError("NOT_IMPLEMENTED", "裂隙强化三选一在 M3 实现")
    raise RuleError("RULE_EXCEPTION", "未知的格内容：%r" % (kind,))
