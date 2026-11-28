"""M1 验收（建局）：T01 固定 seed、T02 蛇形选秀、T03 千 seed 部署。"""

import json
import unittest

from nexus.core.constants import manhattan, tile_name, tile_y
from nexus.core.data.registry import DataRegistry
from nexus.core.engine import setup, setup_layout
from nexus.core.engine.rules_engine import RulesEngine
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ActionKind, ContentKind, PartnerKind, Phase, Terrain
from tests.helpers import Harness, registry


def _direct_game(reg, seed, start0, start1):
    """不经引擎、直接调用建局函数（T03 要跑 1000 次，需要快）。"""
    state = setup.new_state(reg, seed)
    while state.phase == Phase.DRAFT:
        player = state.active_player
        free = [slot.unit_id for slot in state.draft.slots if slot.owner is None]
        setup.apply_draft_pick(state, reg, player, free[seed % len(free)])
        if state.phase == Phase.DRAFT:
            state.active_player = state.draft.current_player(list(reg.ruleset.draft_order))
    for player, start in ((0, start0), (1, start1)):
        initial = state.deploy.initial_unit_ids[player]
        ambush = [uid for uid in state.players[player].roster_ids if uid != initial][0]
        state.deploy.submissions[player] = setup_layout.DeploySubmission(
            initial_unit_id=initial, initial_tile=start,
            ambush_unit_id=ambush, ambush_tile=start + 1)
    setup_layout.finish_deploy(state, reg)
    return state


class TestT01DeterministicSeed(unittest.TestCase):
    def test_T01_same_seed_same_game(self):
        reg = registry()
        first, second = RulesEngine.new_game(reg, 20261128), RulesEngine.new_game(reg, 20261128)
        self.assertEqual(state_hash(first.state), state_hash(second.state))
        self.assertEqual([s.species_id for s in first.state.draft.slots],
                         [s.species_id for s in second.state.draft.slots])
        self.assertEqual(first.state.deck, second.state.deck)
        self.assertEqual([p.hand for p in first.state.players], [p.hand for p in second.state.players])
        # 走同样的命令序列，每个事务后的哈希都一致
        trace = []
        for step in range(3):
            for engine in (first, second):
                player = engine.state.active_player
                legal = engine.legal_commands(player)
                result = engine.apply(legal[step])
                self.assertTrue(result.accepted)
            trace.append(state_hash(first.state))
            self.assertEqual(state_hash(first.state), state_hash(second.state))
        self.assertEqual(len(trace), 3)

    def test_T01_different_seed_different_game(self):
        reg = registry()
        self.assertNotEqual(state_hash(RulesEngine.new_game(reg, 1).state),
                            state_hash(RulesEngine.new_game(reg, 2).state))

    def test_T01_full_game_replay_by_hash(self):
        left, right = Harness(seed=31415), Harness(seed=31415)
        for harness in (left, right):
            harness.start()
        hashes = []
        step = 0
        while left.state.phase == Phase.ACTION and step < 400:
            for harness in (left, right):
                player = harness.state.active_player
                legal = [a for a in harness.legal(player) if a.kind != ActionKind.END]
                action = legal[step % len(legal)] if legal else harness.action(player, ActionKind.END)
                result = harness.engine.apply(action)
                if result.accepted:
                    hashes.append(result.state_hash)
            step += 1
        self.assertEqual([h.hash for h in left.state.history], [h.hash for h in right.state.history])
        self.assertGreater(len(hashes), 50)


class TestT02Draft(unittest.TestCase):
    def test_T02_snake_draft_six_each_no_duplicates(self):
        harness = Harness(seed=11).start()
        state = harness.state
        picked = [slot.unit_id for slot in sorted(state.draft.slots, key=lambda s: s.pick_index)]  # type: ignore[misc]
        self.assertEqual(sorted(picked), list(range(12)))
        order = list(registry().ruleset.draft_order)
        expected_owner = [order[slot.pick_index] for slot in sorted(state.draft.slots, key=lambda s: s.pick_index)]  # type: ignore[misc]
        self.assertEqual([state.draft.slots[u].owner for u in picked], expected_owner)
        for player in (0, 1):
            self.assertEqual(len(state.players[player].roster_ids), 6)
        self.assertEqual(sorted(state.players[0].roster_ids + state.players[1].roster_ids), list(range(12)))
        self.assertEqual(sum(1 for s in state.draft.slots if s.is_open), 6)
        # 每只宝可梦恰好出现一次
        species = sorted(state.units[u].species_id for u in range(12))
        self.assertEqual(species, sorted(registry().base_species_ids))

    def test_T02_dark_picks_do_not_leak(self):
        harness = Harness(seed=5)
        # 先只走 6 步，检查选秀中途的投影
        for _ in range(6):
            harness.act(harness.first_legal(harness.state.active_player, ActionKind.DRAFT_PICK))
        for viewer in (0, 1):
            view = harness.view(viewer)
            for slot in view["draft"]["slots"]:
                if not slot["is_open"] and slot["owner"] != viewer:
                    self.assertIsNone(slot["species_id"], "暗牌身份泄露：%r" % (slot,))
                    self.assertNotIn("stats", slot)
                    self.assertNotIn("skills", slot)
                    for key in ("role", "types", "movement"):
                        self.assertIn(key, slot)      # 定位、属性、移动类型是公开的
                if slot["is_open"]:
                    self.assertIn("stats", slot)
        # 选秀完成后：对手阵容里的暗牌只显示定位/属性/移动类型
        harness.finish_draft()
        for viewer in (0, 1):
            view = harness.view(viewer)
            for entry in view["opponent"]["roster"]:
                if not entry["is_open"]:
                    self.assertIsNone(entry["species_id"])
                    self.assertNotIn("stats", entry)
                    self.assertIn("role", entry)
            self.assertEqual(len(view["own_units"]), 6)
            self.assertEqual(len(view["opponent"]["roster"]), 6)


class TestT03Deployment(unittest.TestCase):
    def test_T03_thousand_seeds_legal_layout(self):
        reg = registry()
        rows_by_half = {0: [0, 1, 2, 3], 1: [5, 6, 7, 8]}
        dark = (Terrain.PLAIN, Terrain.GRASS, Terrain.HIGH)
        for seed in range(1000):
            state = _direct_game(reg, seed, 13, 67)      # E2 与 E8 作为起点
            units = state.units
            positions = [u.position for u in units]
            self.assertEqual(len(set(positions)), 12, "seed %d：单位重叠" % seed)
            for unit in units:
                tile = state.tiles[unit.position]  # type: ignore[index]
                self.assertIn(reg.terrain[unit.position], dark, "seed %d：伙伴放在非陆地格" % seed)
                if unit.partner_kind == PartnerKind.INITIAL:
                    self.assertEqual(unit.life.name, "ACTIVE")
                    self.assertEqual(tile.occupant_id, unit.id)
                else:
                    self.assertEqual(unit.life.name, "DORMANT")
                    self.assertEqual(tile.content_kind, ContentKind.DORMANT_UNIT)
                    self.assertEqual(tile.content_payload, unit.id)
            for player in (0, 1):
                mine = [u for u in units if u.owner == player]
                kinds = sorted(u.partner_kind.name for u in mine)
                self.assertEqual(kinds, ["AMBUSH", "CENTRAL", "CENTRAL", "INITIAL", "REGIONAL", "REGIONAL"])
                initial = next(u for u in mine if u.partner_kind == PartnerKind.INITIAL)
                regionals = [u for u in mine if u.partner_kind == PartnerKind.REGIONAL]
                home = reg.ruleset.regional_rows(player)
                self.assertTrue(all(tile_y(u.position) in home for u in regionals))
                self.assertTrue(any(manhattan(u.position, initial.position) <= 3 for u in regionals))
                central_rows = sorted(tile_y(u.position) for u in mine if u.partner_kind == PartnerKind.CENTRAL)
                self.assertEqual(central_rows, [3, 5])           # 第 4 行、第 6 行各一只
                ambush = next(u for u in mine if u.partner_kind == PartnerKind.AMBUSH)
                self.assertLessEqual(manhattan(ambush.position, initial.position), 2)
                self.assertIn(tile_y(ambush.position), reg.ruleset.home_rows(player))
                self.assertIn(tile_y(initial.position), reg.ruleset.home_rows(player))
            counts = {"items": 0, "fragments": 0, "traps": 0, "rifts": 0}
            voltorb = decoy = 0
            for half in (0, 1):
                kinds = [t.content_kind for idx, t in enumerate(state.tiles)
                         if tile_y(idx) in rows_by_half[half]]
                items = sum(1 for k in kinds if k == ContentKind.ITEM)
                fragments = sum(1 for k in kinds if k == ContentKind.FRAGMENT)
                traps = sum(1 for k in kinds if k in (ContentKind.VOLTORB, ContentKind.DECOY))
                rifts = sum(1 for k in kinds if k == ContentKind.RIFT)
                self.assertEqual((items, fragments, traps, rifts), (4, 3, 2, 1), "seed %d half %d" % (seed, half))
                counts["items"] += items
                counts["fragments"] += fragments
                counts["traps"] += traps
                counts["rifts"] += rifts
                voltorb += sum(1 for k in kinds if k == ContentKind.VOLTORB)
                decoy += sum(1 for k in kinds if k == ContentKind.DECOY)
                for player in ([0] if half == 0 else [1]):
                    initial = next(u for u in units if u.owner == player and u.partner_kind == PartnerKind.INITIAL)
                    near = [idx for idx, t in enumerate(state.tiles)
                            if manhattan(idx, initial.position) <= 3
                            and t.content_kind in (ContentKind.ITEM, ContentKind.FRAGMENT)]
                    self.assertTrue(near, "seed %d：玩家 %d 起点 3 格内没有资源" % (seed, player))
                    # 起点保障只看自己这一半区的资源
                    self.assertTrue(all(tile_y(idx) in rows_by_half[half] for idx in near))
            self.assertEqual((voltorb, decoy), (3, 1))
            self.assertEqual(counts, {"items": 8, "fragments": 6, "traps": 4, "rifts": 2})
            items = sorted(reg.cards[state.card_defs[i]].id for i in state.map_items.values())
            self.assertEqual(items, ["energy_drink", "energy_drink", "eviolite", "evolution_stone",
                                     "potion", "potion", "scanner", "smoke_bomb"])
            # 初始伙伴与潜伏伙伴由系统随机抽取/指定；其余四只都是系统随机放置
            self.assertEqual(len(state.deck) + sum(len(p.hand) for p in state.players), 40)


if __name__ == "__main__":
    unittest.main()
