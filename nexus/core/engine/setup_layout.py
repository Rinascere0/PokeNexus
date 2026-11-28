"""地图自动布局与部署收尾（规格书 §6、设计 04A §2.3）。

1. 两只区域伙伴：己方前三行的合法陆地格，至少一只距初始伙伴 ≤ 3
2. 两只中央伙伴：第 4 行、第 6 行各一只（哪只去哪行随机）
3. 上半区（1–4 行）与下半区（6–9 行）各放 4 道具、3 碎片、2 陷阱、1 裂隙
   道具：每半区 伤药 + 能量饮料 + 从 4 件池中**全局无放回**分到的 2 件
   陷阱：全图 3 雷电球 + 1 拟态，拟态落在哪个半区随机
4. 起点保障：每方初始格 3 距离内至少一个道具或碎片，否则把同半区的某个资源
   与起点附近的一个空格互换；没法换就整体重来
最多重试 100 次，仍失败抛 SetupError。
"""

from typing import Any, Dict, List, Optional, Set, Tuple

from ..constants import TILE_COUNT, manhattan, tile_y
from ..data.registry import DataRegistry
from ..enums import ContentKind, PartnerKind, Phase, UnitLife
from ..model_game import DeploySubmission, GameState
from ..systems import board
from .setup import SetupError

_TRAP_WORDS = ("voltorb", "decoy")
_RESOURCE_WORDS = ("fragment", "rift")


def _half_rows(player: int) -> List[int]:
    return [0, 1, 2, 3] if player == 0 else [5, 6, 7, 8]


def try_layout(state: GameState, registry: DataRegistry) -> Optional[Dict[str, Any]]:
    rules = registry.ruleset
    deploy = rules.deploy
    rng = state.rng
    taken = set()  # type: Set[int]
    for sub in state.deploy.submissions:
        if sub is not None:
            taken.add(sub.initial_tile)
            taken.add(sub.ambush_tile)

    def free(rows) -> List[int]:
        out = []  # type: List[int]
        for tile in range(TILE_COUNT):
            if tile_y(tile) in rows and registry.terrain[tile] in board.DARK and tile not in taken:
                out.append(tile)
        return out

    def remaining(player: int) -> List[int]:
        sub = state.deploy.submissions[player]
        initial = state.deploy.initial_unit_ids[player]
        ambush = sub.ambush_unit_id if sub is not None else None
        return [uid for uid in state.players[player].roster_ids if uid not in (initial, ambush)]

    units_plan = {}  # type: Dict[int, Tuple[int, PartnerKind]]
    for player in (0, 1):
        regionals = remaining(player)[:2]
        picks = rng.sample(free(deploy["regional_rows"][str(player)]), len(regionals))
        start = state.deploy.submissions[player].initial_tile
        if all(manhattan(tile, start) > int(deploy["regional_near_distance"]) for tile in picks):
            return None
        for uid, tile in zip(regionals, picks):
            units_plan[uid] = (tile, PartnerKind.REGIONAL)
            taken.add(tile)
    central_rows = [int(r) for r in deploy["central_rows"]]
    for player in (0, 1):
        centrals = remaining(player)[2:]
        if rng.bounded(2) == 0:
            centrals = list(reversed(centrals))
        for uid, row in zip(centrals, central_rows):
            tile = rng.choice(free([row]))
            units_plan[uid] = (tile, PartnerKind.CENTRAL)
            taken.add(tile)

    map_rules = rules.map_rules
    pool = rng.sample(sorted(map_rules["side_items_pool"]), len(map_rules["side_items_pool"]))
    decoy_half = rng.bounded(2)
    content = {}  # type: Dict[int, str]
    for half in (0, 1):
        rows = _half_rows(half)
        candidates = [t for t in range(TILE_COUNT)
                      if tile_y(t) in rows and state.tiles[t].content_kind == ContentKind.EMPTY
                      and t not in taken]
        kinds = []  # type: List[str]
        kinds += list(map_rules["side_items_fixed"])
        kinds += pool[half * 2:half * 2 + 2]
        kinds += ["fragment"] * int(map_rules["fragments_per_side"])
        kinds += ["rift"] * int(map_rules["rifts_per_side"])
        traps = int(map_rules["traps_per_side"])
        decoys = traps - 1 if half == decoy_half else 0
        kinds += ["decoy"] * decoys + ["voltorb"] * (traps - decoys)
        picks = rng.sample(candidates, len(kinds))
        for tile, word in zip(picks, rng.sample(kinds, len(kinds))):
            content[tile] = word

    for player in (0, 1):
        start = state.deploy.submissions[player].initial_tile
        distance = int(deploy["resource_near_distance"])
        rows = _half_rows(player)
        resources = sorted(t for t, word in content.items()
                           if word not in _TRAP_WORDS and word not in _RESOURCE_WORDS and tile_y(t) in rows)
        if any(manhattan(tile, start) <= distance for tile in resources):
            continue
        blanks = sorted(t for t in range(TILE_COUNT)
                        if tile_y(t) in rows and t not in content and t not in taken
                        and state.tiles[t].content_kind == ContentKind.EMPTY
                        and manhattan(t, start) <= distance)
        if not resources or not blanks:
            return None
        source = rng.choice(resources)
        target = rng.choice(blanks)
        content[target] = content.pop(source)
    return {"units": units_plan, "content": content}


def finish_deploy(state: GameState, registry: DataRegistry) -> None:
    rules = registry.ruleset
    plan = None  # type: Optional[Dict[str, Any]]
    for _attempt in range(int(rules.deploy["layout_retries"])):
        plan = try_layout(state, registry)
        if plan is not None:
            break
    if plan is None:
        raise SetupError("自动布局 %d 次仍失败，请重新部署" % int(rules.deploy["layout_retries"]))
    for uid, (tile, kind) in sorted(plan["units"].items()):
        unit = state.units[uid]
        unit.position = tile
        unit.life = UnitLife.DORMANT
        unit.partner_kind = kind
        state.tiles[tile].set_content(ContentKind.DORMANT_UNIT, uid)
    next_instance = max(state.card_defs) + 1 if state.card_defs else 1
    for tile, word in sorted(plan["content"].items()):
        if word == "fragment":
            state.tiles[tile].set_content(ContentKind.FRAGMENT)
        elif word == "rift":
            state.tiles[tile].set_content(ContentKind.RIFT)
        elif word == "voltorb":
            state.tiles[tile].set_content(ContentKind.VOLTORB)
        elif word == "decoy":
            state.tiles[tile].set_content(ContentKind.DECOY)
        else:
            state.card_defs[next_instance] = word
            state.map_items[tile] = next_instance
            state.tiles[tile].set_content(ContentKind.ITEM, next_instance)
            next_instance += 1
    for player in (0, 1):
        sub = state.deploy.submissions[player]  # type: DeploySubmission
        initial = state.units[sub.initial_unit_id]
        initial.position = sub.initial_tile
        initial.life = UnitLife.ACTIVE
        initial.located = True
        initial.ep = min(int(rules.ep_initial), initial.max_ep)
        initial.partner_kind = PartnerKind.INITIAL
        state.tiles[sub.initial_tile].clear_content()
        state.tiles[sub.initial_tile].occupant_id = initial.id
        ambush = state.units[sub.ambush_unit_id]
        ambush.position = sub.ambush_tile
        ambush.life = UnitLife.DORMANT
        ambush.located = True
        ambush.partner_kind = PartnerKind.AMBUSH
        state.tiles[sub.ambush_tile].set_content(ContentKind.DORMANT_UNIT, ambush.id)
    state.deploy.layout_done = True
    state.round = 1
    state.phase = Phase.ROUND_START
