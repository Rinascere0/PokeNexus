"""建局：初始状态、初始伙伴抽取、地图自动布局。

RNG 消耗顺序（固定）：
1. new_game：洗选秀槽 → 生成并洗牌 40 张卡 → 按 A/B/A/B/A/B 抽初始手牌
2. 选秀结束：为玩家 0、1 各抽一名初始伙伴（对局开始后才向拥有者展示）
3. 双方部署提交后：自动布局（见 ``try_layout``）
"""

from typing import Any, Dict, List, Optional, Tuple

from ..constants import TILE_COUNT, manhattan, tile_y
from ..data.registry import DataRegistry
from ..enums import ActionKind, ContentKind, PartnerKind, Phase, UnitLife
from ..model_game import DeploySubmission, DraftSlot, GameState, PlayerState
from ..model_units import TileState, UnitState
from ..rng import Rng
from ..systems import board

SCHEMA_VERSION = 1
_RESOURCE_WORDS = ("fragment", "rift")   # 不是卡牌 ID 的资源种类


class SetupError(Exception):
    """自动布局 100 次仍失败：允许重新部署。"""


def make_unit(unit_id: int, species_id: str, registry: DataRegistry) -> UnitState:
    species = registry.species[species_id]
    skills = list(species.skills)
    return UnitState(
        id=unit_id, owner=-1, species_id=species_id, base_species_id=species_id,
        types=list(species.types), role=species.role, movement=species.movement,
        hp=species.stats.hp, max_hp=species.stats.hp, atk=species.stats.atk,
        arm=species.stats.arm, mov=species.stats.mov, max_ep=int(registry.ruleset.ep_max),
        skills=skills, skill_exclusive=[False] * len(skills), life=UnitLife.DORMANT,
    )


def new_state(registry: DataRegistry, seed: int) -> GameState:
    rules = registry.ruleset
    rng = Rng(seed)
    state = GameState(schema_version=SCHEMA_VERSION, ruleset_hash=registry.ruleset_hash,
                      seed=seed, rng=rng, phase=Phase.DRAFT)
    for terrain in registry.terrain:
        tile = TileState(terrain=terrain)
        if terrain not in board.SPECIAL:
            tile.set_content(ContentKind.EMPTY)
        state.tiles.append(tile)
    pool = list(registry.base_species_ids)
    rng.shuffle(pool)
    for index, species_id in enumerate(pool):
        state.draft.slots.append(DraftSlot(unit_id=index, species_id=species_id,
                                           is_open=index < rules.open_draft_slots))
        state.units.append(make_unit(index, species_id, registry))
    instance = 1
    for card_id in sorted(registry.cards):
        for _ in range(registry.cards[card_id].count):
            state.card_defs[instance] = card_id
            state.deck.append(instance)
            instance += 1
    rng.shuffle(state.deck)
    state.players = [PlayerState(id=0), PlayerState(id=1)]
    state.deploy.submissions = [None, None]
    state.deploy.initial_unit_ids = [None, None]
    for _ in range(rules.hand_initial):
        for player in state.players:
            player.hand.append(state.deck.pop())
    state.active_player = state.draft.current_player(list(rules.draft_order)) or 0
    return state


def draw_initial_partners(state: GameState, registry: DataRegistry) -> None:
    for player in state.players:
        roster = sorted(player.roster_ids)
        state.deploy.initial_unit_ids[player.id] = state.rng.choice(roster)


def apply_draft_pick(state: GameState, registry: DataRegistry, player: int, slot: int) -> None:
    picked = state.draft.slots[slot]
    picked.owner = player
    picked.pick_index = state.draft.index
    state.players[player].roster_ids.append(slot)
    state.units[slot].owner = player
    state.draft.index += 1
    if state.draft.index >= len(state.draft.slots):
        draw_initial_partners(state, registry)
        state.phase = Phase.DEPLOY
        state.active_player = 0


def _free_tiles(state: GameState, registry: DataRegistry, rows, taken) -> List[int]:
    out = []  # type: List[int]
    for tile in range(TILE_COUNT):
        if tile_y(tile) in rows and registry.terrain[tile] in board.DARK and tile not in taken:
            out.append(tile)
    return out


def _remaining(state: GameState, player: int) -> List[int]:
    sub = state.deploy.submissions[player]
    initial = state.deploy.initial_unit_ids[player]
    ambush = sub.ambush_unit_id if sub is not None else None
    return [uid for uid in state.players[player].roster_ids if uid not in (initial, ambush)]
