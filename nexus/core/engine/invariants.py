"""事务后不变量。测试与调试模式下每个事务都断言；违反即抛 InvariantError（事务回滚）。"""

from ..enums import ContentKind, Phase, UnitLife
from ..model_game import GameState
from ..systems import board, control, victory


class InvariantError(Exception):
    """状态不满足不变量。"""


def _fail(message: str) -> None:
    raise InvariantError(message)


def check(state: GameState, registry) -> None:
    _check_units(state)
    _check_players(state, registry)
    _check_tiles(state, registry)
    _check_cards(state)
    _check_growth(state, registry)
    _check_control(state, registry)
    _check_pending(state)
    _check_phase(state)


def _check_units(state: GameState) -> None:
    seen = set()
    placed = state.deploy.layout_done          # 部署完成前，休眠单位还没有位置
    for unit in state.units:
        if unit.life != UnitLife.DEFEATED:
            if not (1 <= unit.hp <= unit.max_hp):
                _fail("单位 %d HP 越界：%d/%d" % (unit.id, unit.hp, unit.max_hp))
            if unit.position is None:
                if unit.life == UnitLife.ACTIVE or placed:
                    _fail("单位 %d 应当有位置却没有" % unit.id)
            elif unit.position in seen:
                _fail("单位 %d 与其他单位位置重复：%s" % (unit.id, unit.position))
            else:
                seen.add(unit.position)
        else:
            if unit.position is not None or unit.hp > 0 or unit.statuses:
                _fail("被击倒的单位 %d 仍有位置/HP/异常" % unit.id)
        if not (0 <= unit.ep <= unit.max_ep):
            _fail("单位 %d EP 越界：%d/%d" % (unit.id, unit.ep, unit.max_ep))
        if unit.atk < 0 or unit.arm < 0 or unit.mov < 1 or unit.max_ep < 0:
            _fail("单位 %d 面板非法" % unit.id)
        if unit.life != UnitLife.ACTIVE and (unit.statuses or unit.shield or unit.vigilance):
            _fail("非激活单位 %d 带有异常/护盾/警戒" % unit.id)
        for status in unit.statuses:
            if status.remaining < 1:
                _fail("单位 %d 的异常 %s 剩余时长 < 1" % (unit.id, status.kind.name))
        if unit.shield < 0:
            _fail("单位 %d 护盾为负" % unit.id)


def _check_players(state: GameState, registry) -> None:
    limit = registry.ruleset.hand_limit
    cap = registry.ruleset.shield_cap
    for player in state.players:
        if player.ap < 0:
            _fail("玩家 %d AP 为负：%d" % (player.id, player.ap))
        if len(player.hand) > limit:
            _fail("玩家 %d 手牌超过上限：%d" % (player.id, len(player.hand)))
        if player.fragments < 0 or player.cp < 0:
            _fail("玩家 %d 碎片或 CP 为负" % player.id)
    for unit in state.units:
        if unit.shield > cap:
            _fail("单位 %d 护盾超过上限 %d" % (unit.id, cap))


def _check_tiles(state: GameState, registry) -> None:
    for tile_index, tile in enumerate(state.tiles):
        has_content = tile.content_kind != ContentKind.NONE
        if tile.cleared == has_content:
            _fail("格 %d 的 cleared 与内容不一致" % tile_index)
        if has_content and tile.occupant_id is not None:
            _fail("格 %d 既有内容又有占据者" % tile_index)
        if has_content and registry.terrain[tile_index] not in board.DARK:
            _fail("格 %d 的地形不应承载内容：%s" % (tile_index, registry.terrain[tile_index].name))
        if tile.content_kind == ContentKind.DORMANT_UNIT:
            unit = state.units[tile.content_payload]  # type: ignore[index]
            if unit.life != UnitLife.DORMANT or unit.position != tile_index:
                _fail("格 %d 的休眠单位 %d 状态不一致" % (tile_index, unit.id))
        if tile.occupant_id is not None:
            unit = state.units[tile.occupant_id]
            if unit.life != UnitLife.ACTIVE or unit.position != tile_index:
                _fail("格 %d 的占据者 %d 不是激活单位或位置不符" % (tile_index, unit.id))
    for unit in state.units:
        if unit.life == UnitLife.DORMANT:
            if unit.position is None:
                continue                         # 尚未部署
            tile = state.tiles[unit.position]  # type: ignore[index]
            if tile.content_kind != ContentKind.DORMANT_UNIT or tile.content_payload != unit.id:
                _fail("休眠单位 %d 不在其位置的格内容里" % unit.id)
        elif unit.life == UnitLife.ACTIVE:
            tile = state.tiles[unit.position]  # type: ignore[index]
            if tile.occupant_id != unit.id:
                _fail("激活单位 %d 不是其位置的占据者" % unit.id)
            if not board.unit_can_stand(unit, tile):
                _fail("单位 %d 停在了不可停留的地形上：%s" % (unit.id, tile.terrain.name))


def _check_cards(state: GameState) -> None:
    ids = list(state.deck) + list(state.discard) + list(state.map_items.values())
    for player in state.players:
        ids += list(player.hand)
    if len(ids) != len(set(ids)):
        _fail("卡实例 ID 重复")
    for instance in ids:
        if instance not in state.card_defs:
            _fail("卡实例 %r 没有定义" % (instance,))


def _check_growth(state: GameState, registry) -> None:
    """培养、强化、链接的账目：不为负、不超上限、链接成员必须活着。
    技能槽上限不在这里查——测试夹具会给单位塞进任意多的技能来逐一检验。"""
    extra_cap = registry.ruleset.max_extra_ap
    remainder_cap = int(registry.ruleset.growth["support_rp_threshold"]) - 1
    for player in state.players:
        if player.fragments < 0 or player.extra_ap_used > extra_cap:
            _fail("玩家 %d 碎片为负或额外 AP 超上限" % player.id)
        if player.fusion is not None:
            for unit_id in (player.fusion.unit_a, player.fusion.unit_b):
                if state.units[unit_id].is_defeated:
                    _fail("玩家 %d 的链接成员 %d 已被击倒，链接应当失效" % (player.id, unit_id))
    for unit in state.units:
        if (unit.xp < 0 or unit.rp < 0 or not 0 <= unit.heal_remainder <= remainder_cap
                or not 0 <= unit.intercept_remainder <= remainder_cap):
            _fail("单位 %d 的 XP/RP/余量越界" % unit.id)
        if len(unit.skills) != len(unit.skill_exclusive):
            _fail("单位 %d 的技能与专属标记长度不一致" % unit.id)


def _check_control(state: GameState, registry) -> None:
    """事务结束时：留下的控制必须稳定；留下的宣言必须仍成立。"""
    for index, tile in enumerate(state.tiles):
        if tile.claim_owner is not None and not control.is_stable(state, index):
            _fail("格 %d 的控制已不稳定却没有被清除" % index)
    if state.phase == Phase.FINISHED:
        return
    for player in state.players:
        if player.declaration is not None and not victory.maintenance_holds(state, registry.ruleset, player.id):
            _fail("玩家 %d 的宣言已失效却没有被取消" % player.id)


def _check_pending(state: GameState) -> None:
    """待选择只在 PENDING_CHOICE 阶段存在；强化候选只在 AUGMENT_CHOICE 阶段存在。"""
    if (state.pending_choice is None) != (state.phase != Phase.PENDING_CHOICE):
        _fail("pending_choice 与阶段不一致：%s" % state.phase.name)
    if (state.augment is None) != (state.phase != Phase.AUGMENT_CHOICE):
        _fail("augment 与阶段不一致：%s" % state.phase.name)


def _check_phase(state: GameState) -> None:
    if not (0 <= state.active_player < len(state.players)):
        _fail("active_player 非法")
    if state.phase not in (Phase.DRAFT, Phase.DEPLOY, Phase.AUGMENT_CHOICE, Phase.ACTION,
                           Phase.PENDING_CHOICE, Phase.FINISHED, Phase.ROUND_START, Phase.ROUND_END):
        _fail("未知阶段")
    if state.phase == Phase.ACTION:
        for player in state.players:
            if player.ap < 0:
                _fail("行动阶段 AP 为负")
