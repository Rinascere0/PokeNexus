"""测试夹具：把引擎驱动到需要的局面。

这里的函数直接读写真值（``engine.state``），**只给测试用**——用来摆放单位、清空暗格、
构造特定场景。界面与 AI 永远不经过这里。
"""

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from nexus.core.actions import ActionResult, GameAction
from nexus.core.constants import tile_id, tile_name
from nexus.core.data.registry import DataRegistry
from nexus.core.engine.rules_engine import RulesEngine
from nexus.core.enums import ActionKind, ContentKind, Phase, UnitLife

_REGISTRY = None  # type: Optional[DataRegistry]


def registry() -> DataRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = DataRegistry.load()
    return _REGISTRY


class Harness(object):
    def __init__(self, seed: int = 1) -> None:
        self.registry = registry()
        self.engine = RulesEngine.new_game(self.registry, seed)
        self.seed = seed

    # ------------------------------------------------------------------ 基本访问
    @property
    def state(self):
        return self.engine.state

    def view(self, player: int) -> Dict[str, Any]:
        return self.engine.view_for(player)

    def legal(self, player: int) -> List[GameAction]:
        return self.engine.legal_commands(player)

    def act(self, action: GameAction) -> ActionResult:
        result = self.engine.apply(action)
        if not result.accepted:
            raise AssertionError("命令被拒绝：%s（%s）" % (result.error_code, action.to_dict()))
        return result

    def try_act(self, action: GameAction) -> ActionResult:
        action.expected_revision = self.state.revision
        return self.engine.apply(action)

    def action(self, player: int, kind: ActionKind, **kwargs) -> GameAction:
        return GameAction(player, self.state.revision, kind, **kwargs)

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

    def clear_around(self, tile: int, radius: int = 2) -> None:
        """把 tile 周围的空暗格清掉（保留资源与休眠单位）。"""
        from nexus.core.constants import within
        for other in within(tile, radius, include_self=True):
            if self.state.tiles[other].content_kind == ContentKind.EMPTY:
                self.state.tiles[other].clear_content()

    def pass_round(self) -> None:
        """双方结束轮次，直到进入下一轮（或对局结束）。"""
        guard = 0
        while self.state.phase == Phase.ACTION and guard < 6:
            self.act(self.action(self.state.active_player, ActionKind.END))
            guard += 1

    def end_turn(self, player: int) -> ActionResult:
        return self.act(self.action(player, ActionKind.END))

    def take_turn(self, player: int) -> None:
        """若当前不是 player 的回合，让当前行动方结束，从而轮到 player。"""
        guard = 0
        while self.state.phase == Phase.ACTION and self.state.active_player != player and guard < 3:
            self.act(self.action(self.state.active_player, ActionKind.END))
            guard += 1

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

    def dumps(self, obj: Any) -> str:
        return json.dumps(obj, sort_keys=True, ensure_ascii=False)
