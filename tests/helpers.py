"""测试夹具：把引擎驱动到需要的局面。

这里的函数直接读写真值（``engine.state``），**只给测试用**——用来摆放单位、清空暗格、
构造特定场景。界面与 AI 永远不经过这里。
"""

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from nexus.ai.rule_agent import RuleAgent
from nexus.core.actions import ActionResult, GameAction
from nexus.core.constants import tile_id, tile_name
from nexus.core.data.registry import DataRegistry
from nexus.core.engine.rules_engine import RulesEngine
from nexus.core.enums import ActionKind, ContentKind, Phase, UnitLife

_REGISTRY = None  # type: Optional[DataRegistry]

#: 自动过关强化三选一时偏好的强化：只挑对既有结算影响最小的（M1/M2 的测试不关心强化）。
#: 每一行是一个池内的偏好顺序；不在候选里就顺延。
QUIET_AUGMENTS = (
    "resource_recycle", "weather_cycle", "hold_ground", "void_within", "grass_ambush", "nimble_steps",
    "omniscience", "lone_monarch", "sixth_sense", "first_strike", "counter_balance", "energy_reserve",
    "little_giant", "last_stand", "energy_surge", "mutual_support", "final_resonance", "battle_momentum",
)
CHOICE_PHASES = (Phase.AUGMENT_CHOICE, Phase.PENDING_CHOICE)


def registry() -> DataRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = DataRegistry.load()
    return _REGISTRY


#: 少见的行动：规则 AI 几乎从不主动去用（弃牌转换在 60 局里一次都没选过）。测试里让它们在合法时优先被选，
#: 好把每一条规则、每一种命令都在界面上走到。
RARE_ACTIONS = ("DISCARD_FOR_ENERGY", "SPECIALIZE", "CHARGE", "DRAW", "GUARD", "EMERGENCY_WAKE")


class CuriousAgent(RuleAgent):
    """规则 AI，但只要列表里的行动现在合法就先做它。只给测试用。"""

    def __init__(self, priority=RARE_ACTIONS) -> None:
        RuleAgent.__init__(self)
        self.priority = tuple(priority)

    def decide(self, context):
        for name in self.priority:
            option = next((o for o in context.options if o.action.kind.name == name), None)
            if option is not None:
                return option.action
        return RuleAgent.decide(self, context)


class Harness(object):
    def __init__(self, seed: int = 1) -> None:
        self.registry = registry()
        self.engine = RulesEngine.new_game(self.registry, seed)
        self.seed = seed
        # 对局进入"强化三选一 / 待选择"时夹具是否自动替双方选完（选影响最小的选项）。
        # 要检验这两个阶段本身的测试把它设为 False，自己提交 CHOOSE。
        self.auto_choices = True
        self._resolving = False       # 正在自动走选择阶段（此时提交的 CHOOSE 不是测试提交的命令）
        self._frozen = None  # type: Optional[Tuple[List, List[List]]]
        # 自动选完之后 engine.last_events 已被选择的事务覆盖；把测试真正提交的那一步的事件留在这里

    # ------------------------------------------------------------------ 基本访问
    @property
    def state(self):
        return self.engine.state

    def view(self, player: int) -> Dict[str, Any]:
        return self.engine.view_for(player)

    def legal(self, player: int) -> List[GameAction]:
        return self.engine.legal_commands(player)

    def act(self, action: GameAction) -> ActionResult:
        if not self._resolving:
            self._frozen = None
        if self.auto_choices and action.kind != ActionKind.CHOOSE:
            self.resolve_choices()                 # 上一步把对局带进了选择阶段：先替双方选完
            action.expected_revision = self.state.revision
        result = self.engine.apply(action)
        if not result.accepted:
            raise AssertionError("命令被拒绝：%s（%s）" % (result.error_code, action.to_dict()))
        if self.auto_choices and action.kind != ActionKind.CHOOSE and self.state.phase in CHOICE_PHASES:
            # 这一步触发了选择阶段：先把它的真值事件与双方各自看到的版本留底，再自动选完
            self._frozen = (list(self.engine.last_events),
                            [self.engine.events_for(p) for p in range(len(self.state.players))])
            self.resolve_choices()
        return result

    def resolve_choices(self) -> None:
        """自动走完选择阶段：强化三选一取偏好顺序里最靠前的候选，待选择一律放弃或跳过。"""
        guard = 0
        self._resolving = True
        try:
            while self.state.phase in CHOICE_PHASES and guard < 8:
                self.act(self.pick_choice(self.state.active_player))
                guard += 1
        finally:
            self._resolving = False
        assert self.state.phase not in CHOICE_PHASES, "选择阶段没有走完"

    def pick_choice(self, player: int) -> GameAction:
        legal = self.legal(player)
        assert legal, "玩家 %d 在 %s 阶段没有合法的选择" % (player, self.state.phase.name)
        if self.state.phase == Phase.PENDING_CHOICE:
            for action in legal:
                if action.choice_ids == ["skip"]:
                    return action
        def rank(action: GameAction):
            augment_id = action.choice_ids[0]
            return (QUIET_AUGMENTS.index(augment_id) if augment_id in QUIET_AUGMENTS else len(QUIET_AUGMENTS),)
        return min(legal, key=rank)

    def try_act(self, action: GameAction) -> ActionResult:
        action.expected_revision = self.state.revision
        return self.engine.apply(action)

    def action(self, player: int, kind: ActionKind, **kwargs) -> GameAction:
        return GameAction(player, self.state.revision, kind, **kwargs)

    def act_as(self, player: int, action: GameAction) -> ActionResult:
        """让 player 行动（交接行动权，不消耗 AP），执行并断言被接受。"""
        self.set_actor(player)
        return self.act(action)

    def preview_as(self, player: int, action: GameAction) -> Dict[str, Any]:
        """让 player 成为行动者之后再看预览（预览要求行动者正是当前行动方）。"""
        self.set_actor(player)
        return self.engine.preview(player, action)

    def unit(self, owner: int, species: str):
        for candidate in self.state.units:
            if candidate.owner == owner and candidate.species_id == species:
                return candidate
        raise AssertionError("玩家 %d 没有 %s" % (owner, species))

    def unit_by_id(self, unit_id: int):
        return self.state.units[unit_id]

    # ------------------------------------------------------------------ 建局
    def finish_draft(self, priority: Optional[Dict[int, List[str]]] = None,
                     pick_index: Callable[[int, int], int] = None) -> None:  # type: ignore[assignment]
        """走完选秀。priority：每个玩家优先挑选的物种顺序；其余按候选顺序取第 pick_index 个。"""
        priority = priority or {}
        while self.state.phase == Phase.DRAFT:
            player = self.state.active_player
            legal = self.legal(player)
            wanted = priority.get(player, [])
            chosen = None
            for species_id in wanted:
                for candidate in legal:
                    slot = self.state.draft.slots[candidate.payload["slot"]]
                    if slot.species_id == species_id:
                        chosen = candidate
                        break
                if chosen is not None:
                    break
            if chosen is None:
                idx = pick_index(player, len(legal)) if pick_index else 0
                chosen = legal[idx % len(legal)]
            self.act(chosen)

    def deploy(self, player: int, start: int, ambush_tile: int, ambush_species: Optional[str] = None) -> None:
        """提交一方的部署。默认选阵容里（非初始伙伴）的第一只做潜伏伙伴。"""
        initial = self.state.deploy.initial_unit_ids[player]
        roster = [uid for uid in self.state.players[player].roster_ids if uid != initial]
        if ambush_species is not None:
            ambush_id = self.unit(player, ambush_species).id
        else:
            ambush_id = roster[0]
        self.act(self.action(player, ActionKind.DEPLOY,
                             payload={"initial_tile": start, "ambush_unit_id": ambush_id,
                                      "ambush_tile": ambush_tile}))

    def start(self, priority: Optional[Dict[int, List[str]]] = None,
              blue: Tuple[int, int] = (tile_id(4, 1), tile_id(3, 1)),
              red: Tuple[int, int] = (tile_id(4, 7), tile_id(5, 7))) -> "Harness":
        """走完选秀与部署，停在第一轮的行动阶段。"""
        self.finish_draft(priority)
        self.deploy(1, red[0], red[1])
        self.deploy(0, blue[0], blue[1])
        assert self.state.phase == Phase.ACTION and self.state.round == 1
        return self

    # ------------------------------------------------------------------ 摆局面（只给测试用）
    _BENCH = {0: [tile_id(1, 0), tile_id(2, 0), tile_id(3, 0), tile_id(6, 0), tile_id(7, 0), tile_id(8, 0)],
              1: [tile_id(1, 8), tile_id(2, 8), tile_id(3, 8), tile_id(6, 8), tile_id(7, 8)]}

    def arena(self, seed_priority: Optional[Dict[int, List[str]]] = None) -> "Harness":
        """干净场地：走完建局；清掉所有空的暗格与资源；双方初始伙伴挪到 A1 / I9；
        其余休眠伙伴挪到各自最后一行的"板凳席"。之后用 set_active / set_dormant / set_content 摆场景。"""
        self.start(seed_priority)
        state = self.state
        for index, tile in enumerate(state.tiles):
            if tile.content_kind in (ContentKind.EMPTY, ContentKind.ITEM, ContentKind.FRAGMENT,
                                     ContentKind.VOLTORB, ContentKind.DECOY, ContentKind.RIFT):
                tile.clear_content()
                state.map_items.pop(index, None)
        self.set_active(state.deploy.initial_unit_ids[0], 0)
        self.set_active(state.deploy.initial_unit_ids[1], 80)
        bench_index = {0: 0, 1: 0}
        # 先把所有休眠伙伴摘离棋盘，再逐个安排板凳席（有的可能本来就坐在板凳席上）
        for unit in state.units:
            if unit.life == UnitLife.DORMANT:
                state.tiles[unit.position].clear_content()  # type: ignore[index]
                unit.position = None
        for unit in state.units:
            if unit.life == UnitLife.DORMANT:
                spot = self._BENCH[unit.owner][bench_index[unit.owner]]
                bench_index[unit.owner] += 1
                self.set_dormant(unit.id, spot)
        for player in state.players:
            for key in list(player.tile_intel):
                del player.tile_intel[key]
        from nexus.core.systems import visibility
        visibility.recompute_all(state, self.registry.ruleset.vision_range)
        return self

    def set_active(self, unit_id: int, tile: int, hp: Optional[int] = None, ep: Optional[int] = None):
        """把一只单位设为激活并放到 tile（真值直改）。"""
        state = self.state
        unit = state.units[unit_id]
        if unit.life == UnitLife.ACTIVE and unit.position is not None:
            state.tiles[unit.position].occupant_id = None
        elif unit.position is not None and state.tiles[unit.position].content_kind == ContentKind.DORMANT_UNIT:
            state.tiles[unit.position].clear_content()
        assert state.tiles[tile].occupant_id is None, "%s 已被占用" % tile_name(tile)
        state.tiles[tile].clear_content()
        unit.position = tile
        unit.life = UnitLife.ACTIVE
        unit.located = True
        unit.ep = self.registry.ruleset.ep_initial if ep is None else ep
        if hp is not None:
            unit.hp = hp
        state.tiles[tile].occupant_id = unit.id
        return unit

    def set_dormant(self, unit_id: int, tile: int):
        state = self.state
        unit = state.units[unit_id]
        if unit.life == UnitLife.ACTIVE and unit.position is not None:
            state.tiles[unit.position].occupant_id = None
        elif unit.position is not None and state.tiles[unit.position].content_kind == ContentKind.DORMANT_UNIT:
            state.tiles[unit.position].clear_content()
        assert state.tiles[tile].occupant_id is None and state.tiles[tile].content_kind == ContentKind.NONE
        unit.position = tile
        unit.life = UnitLife.DORMANT
        unit.hp = unit.max_hp
        state.tiles[tile].set_content(ContentKind.DORMANT_UNIT, unit_id)
        return unit

    def set_content(self, tile: int, kind: ContentKind, payload: Optional[int] = None) -> None:
        state = self.state
        tile_state = state.tiles[tile]
        assert tile_state.occupant_id is None
        if kind == ContentKind.NONE:
            tile_state.clear_content()
        elif kind == ContentKind.EMPTY:
            tile_state.set_content(ContentKind.EMPTY)
        else:
            tile_state.set_content(kind, payload)

    def set_item(self, tile: int, card_id: str) -> None:
        """在格上放一件地图道具（独立的卡实例）。"""
        state = self.state
        instance = max(state.card_defs) + 1 if state.card_defs else 1
        state.card_defs[instance] = card_id
        state.map_items[tile] = instance
        state.tiles[tile].set_content(ContentKind.ITEM, instance)

    def set_ap(self, player: int, ap: int) -> None:
        self.state.players[player].ap = ap

    def set_round(self, round_no: int) -> None:
        """把当前轮次直接设为 round_no（仍在行动阶段）。"""
        assert self.state.phase == Phase.ACTION, "只能在行动阶段改轮次"
        self.state.round = round_no

    def give_card(self, player: int, card_id: str) -> int:
        """把一张指定的牌放进玩家手牌（真值直改）。返回卡实例 ID。"""
        state = self.state
        instance = max(state.card_defs) + 1 if state.card_defs else 1
        state.card_defs[instance] = card_id
        state.players[player].hand.append(instance)
        return instance

    def give_fragments(self, player: int, count: int) -> None:
        self.state.players[player].fragments += count

    def context(self):
        """一个只给夹具用的 RuleContext（真值直改时调用子系统函数用；它发出的事件被丢弃）。"""
        from nexus.core.engine.context import RuleContext
        return RuleContext(self.state, self.registry, self.state.active_player, self.state.action_id, "SETUP")

    def add_augment(self, player: int, augment_id: str, units=()) -> None:
        """直接给玩家一个强化并结算其"选中即生效"的部分（绕过三选一）。"""
        from nexus.core.systems import augments
        augments.apply_chosen(self.context(), player, augment_id, [int(u) for u in units])

    def defeat(self, unit_id: int) -> None:
        """让一只单位被环境击倒（走正式的击倒结算）。"""
        from nexus.core.systems import damage
        damage.knock_out(self.context(), self.state.units[unit_id], None, cause="setup")

    def kinds_of(self, player: int) -> List[str]:
        """最近一次由测试提交的命令在玩家眼里的事件类型，按顺序。"""
        return [ev.kind for ev in self._events_for(player)]

    def refresh_vision(self) -> None:
        """摆完单位后重算双方视野（真值直改不会自动触发事务末尾的重算）。"""
        from nexus.core.systems import visibility
        visibility.recompute_all(self.state, self.registry.ruleset.vision_range)

    def clear_around(self, tile: int, radius: int = 2) -> None:
        """把 tile 周围的空暗格清掉（保留资源与休眠单位）。"""
        from nexus.core.constants import within
        for other in within(tile, radius, include_self=True):
            if self.state.tiles[other].content_kind == ContentKind.EMPTY:
                self.state.tiles[other].clear_content()

    def pass_round(self, rounds: int = 1) -> None:
        """双方结束轮次，直到恰好过去 ``rounds`` 轮（或对局结束）。之后行动权在新的先手方。"""
        for _ in range(rounds):
            start = self.state.round
            guard = 0
            while self.state.phase == Phase.ACTION and self.state.round == start and guard < 4:
                self.act(self.action(self.state.active_player, ActionKind.END))
                guard += 1
            assert (self.state.round == start + 1 or self.state.phase == Phase.FINISHED), \
                "pass_round 没有进入下一轮（phase=%s round=%d）" % (self.state.phase.name, self.state.round)

    def end_turn(self, player: int) -> ActionResult:
        return self.act(self.action(player, ActionKind.END))

    def take_turn(self, player: int) -> None:
        """若当前不是 player 的回合，让当前行动方结束，从而轮到 player。

        注意：行动方"结束轮次"后本轮不能再行动。测试里要让双方交替行动，用 ``set_actor``。
        """
        guard = 0
        while self.state.phase == Phase.ACTION and self.state.active_player != player and guard < 3:
            self.act(self.action(self.state.active_player, ActionKind.END))
            guard += 1

    def set_actor(self, player: int) -> None:
        """直接把行动权交给 player（真值直改，不消耗 AP）：让双方交替行动而不结束轮次。"""
        assert self.state.phase == Phase.ACTION, "只能在行动阶段交接行动权"
        self.state.active_player = player

    def first_legal(self, player: int, kind: ActionKind, unit_id: Optional[int] = None,
                    pred: Optional[Callable[[GameAction], bool]] = None) -> GameAction:
        for action in self.legal(player):
            if action.kind == kind and (unit_id is None or action.unit_id == unit_id) \
                    and (pred is None or pred(action)):
                return action
        raise AssertionError("没有合法的 %s" % kind.name)

    def legal_of(self, player: int, kind: ActionKind, unit_id: Optional[int] = None) -> List[GameAction]:
        return [a for a in self.legal(player)
                if a.kind == kind and (unit_id is None or a.unit_id == unit_id)]

    def tile_of(self, unit_id: int) -> Optional[int]:
        return self.state.units[unit_id].position

    # ------------------------------------------------------------------ 战斗夹具（真值直改，只给测试用）
    def morph(self, unit_id: int, species_id: str):
        """把一只单位直接改成某个形态：面板、属性、定位、移动、技能。"""
        species = self.registry.species[species_id]
        unit = self.state.units[unit_id]
        unit.species_id = species_id
        unit.base_species_id = species_id
        unit.types = list(species.types)
        unit.role = species.role
        unit.movement = species.movement
        unit.max_hp = species.stats.hp
        unit.hp = species.stats.hp
        unit.atk = species.stats.atk
        unit.arm = species.stats.arm
        unit.mov = species.stats.mov
        unit.stage = species.stage
        unit.skills = list(species.skills)
        unit.skill_exclusive = [False] * len(species.skills)
        return unit

    def learn(self, unit_id: int, skill_id: str):
        """让一只单位额外学会一个技能（用来测试进化技能）。"""
        unit = self.state.units[unit_id]
        if skill_id not in unit.skills:
            unit.skills.append(skill_id)
            unit.skill_exclusive.append(False)
        return unit

    def dormant_of(self, owner: int, index: int = 0):
        """玩家 owner 的第 index 只休眠单位（通常是板凳席上的）。"""
        roster = [u for u in self.state.units if u.owner == owner and u.life == UnitLife.DORMANT]
        return roster[index]

    def _events_for(self, player: int) -> List[Any]:
        """最近一次**由测试提交**的命令在玩家眼里的事件（自动过关的选择不算在内）。"""
        if self._frozen is not None:
            return self._frozen[1][player]
        return self.engine.events_for(player)

    def events_of(self, player: int, kind: str) -> List[Dict[str, Any]]:
        """最近一次 apply 在玩家眼里的某类事件的数据。"""
        return [ev.data for ev in self._events_for(player) if ev.kind == kind]

    def texts_of(self, player: int) -> List[str]:
        return [ev.text for ev in self._events_for(player)]

    def raw_events_of(self, kind: str) -> List[Dict[str, Any]]:
        """最近一次 apply 的真值事件（测试用来核对结算顺序）。"""
        raw = self._frozen[0] if self._frozen is not None else self.engine.last_events
        return [ev.data for ev in raw if ev.kind == kind]

    def dumps(self, obj: Any) -> str:
        return json.dumps(obj, sort_keys=True, ensure_ascii=False)


def duel(blue: str, red: str, blue_tile: int, red_tile: int, seed: int = 3,
         red_hp: Optional[int] = None, ep: int = 3):
    """干净场地上的一对一：从板凳席各取一只单位改成指定形态并激活，轮到蓝方，EP 给足。

    返回 (harness, blue_unit, red_unit)。双方 AP 仍是本轮预算（第 1 轮 6 点）。
    """
    h = Harness(seed).arena()
    u0 = h.morph(h.dormant_of(0).id, blue)
    u1 = h.morph(h.dormant_of(1).id, red)
    h.set_active(u0.id, blue_tile, ep=ep)
    h.set_active(u1.id, red_tile, ep=ep, hp=red_hp)
    h.take_turn(0)
    h.refresh_vision()
    return h, u0, u1
