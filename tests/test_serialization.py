"""序列化与状态哈希（任务 1.1）。"""

import copy
import json
import unittest

from nexus.core.actions import GameAction
from nexus.core.constants import tile_id
from nexus.core.engine.serialization import (
    CodecError, clone, clone_generic, encode, encode_generic, state_from_dict, state_hash, state_to_dict)
from nexus.core.enums import ActionKind, ContentKind, Phase
from tests.helpers import Harness


def mid_game(seed=77):
    h = Harness(seed).arena({0: ["pikachu", "eevee", "pidgey"], 1: ["snorlax", "riolu", "gastly"]})
    pika = h.set_active(h.unit(0, "pikachu").id, tile_id(4, 2))
    h.set_content(tile_id(4, 3), ContentKind.EMPTY)
    h.set_content(tile_id(3, 2), ContentKind.FRAGMENT)
    h.set_item(tile_id(6, 2), "potion")
    h.set_active(h.unit(1, "snorlax").id, tile_id(4, 6))
    h.act(h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=tile_id(4, 3)))
    h.act(h.action(1, ActionKind.DRAW))
    h.act(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[tile_id(5, 2)]))
    return h


class TestCodec(unittest.TestCase):
    def test_fast_codec_matches_generic_and_deepcopy(self):
        state = mid_game().state
        self.assertEqual(encode(state), encode_generic(state))
        self.assertEqual(encode(clone(state)), encode(copy.deepcopy(state)))
        self.assertEqual(encode(clone_generic(state)), encode(copy.deepcopy(state)))

    def test_enums_are_written_as_names(self):
        state = mid_game().state
        raw = state_to_dict(state)
        self.assertEqual(raw["phase"], "ACTION")
        self.assertEqual(raw["units"][0]["life"], "DORMANT")
        self.assertEqual(raw["tiles"][0]["terrain"], "PLAIN")

    def test_roundtrip_preserves_every_field(self):
        state = mid_game().state
        restored = state_from_dict(json.loads(json.dumps(state_to_dict(state))))
        self.assertEqual(encode(state), encode(restored))
        self.assertEqual(state_hash(restored), state_hash(state))

    def test_roundtrip_keeps_types(self):
        restored = state_from_dict(state_to_dict(mid_game().state))
        self.assertEqual(restored.phase, Phase.ACTION)
        self.assertEqual(type(restored.tiles[0].terrain).__name__, "Terrain")
        self.assertIsNone(restored.tiles[0].field_remaining)       # 没有场地的格：None
        self.assertIs(type(restored.tiles[0].cleared), bool)
        self.assertIs(type(restored.units[0].reaction_used), bool)
        self.assertEqual(type(restored.players[0].tile_intel), dict)
        self.assertEqual(type(restored.rng.state), int)

    def test_roundtrip_is_hash_stable_across_a_whole_game(self):
        """存档/读取不能改变任何事务后的哈希，否则回放校验会失败。整局逐步检查。"""
        h = Harness(seed=2718).start()
        step = 0
        while h.state.phase == Phase.ACTION and step < 240:
            player = h.state.active_player
            legal = [a for a in h.legal(player) if a.kind != ActionKind.END]
            action = legal[step % len(legal)] if legal else h.action(player, ActionKind.END)
            result = h.engine.apply(action)
            if result.accepted:
                restored = state_from_dict(json.loads(json.dumps(state_to_dict(h.state))))
                self.assertEqual(state_hash(restored), result.state_hash, "第 %d 步存档往返后哈希变化" % step)
            step += 1
        self.assertGreater(step, 60)


class TestStateHash(unittest.TestCase):
    def test_hash_is_64_hex_and_independent_of_dict_insertion_order(self):
        state = mid_game().state
        digest = state_hash(state)
        self.assertEqual(len(digest), 64)
        # 经过 JSON 往返后，字典的插入顺序变成键的字典序；哈希不应受影响
        roundtripped = state_from_dict(json.loads(json.dumps(state_to_dict(state))))
        self.assertEqual(state_hash(roundtripped), digest)

    def test_history_and_log_are_excluded(self):
        state = mid_game().state
        digest = state_hash(state)
        state.history.append(state.history[-1])
        state.log.append(state.log[-1])
        self.assertEqual(state_hash(state), digest)

    def test_hash_changes_when_any_fact_changes(self):
        state = mid_game().state
        digest = state_hash(state)
        unit = state.active_units(0)[0]
        unit.hp -= 1
        self.assertNotEqual(state_hash(state), digest)
        unit.hp += 1
        self.assertEqual(state_hash(state), digest)
        state.rng.next_u32()
        self.assertNotEqual(state_hash(state), digest)
        state.rng = state.rng.__class__.from_dict(state_to_dict(mid_game().state)["rng"])
        self.assertEqual(state_hash(state), digest)
        state.players[1].fragments += 1
        self.assertNotEqual(state_hash(state), digest)

    def test_hash_is_stable_across_processes_runs(self):
        # 同一进程内两次构造同一 seed 的局面，哈希一致（跨进程的保证来自枚举按名字、集合排序）
        self.assertEqual(state_hash(mid_game(5).state), state_hash(mid_game(5).state))


class TestMalformedInput(unittest.TestCase):
    def test_unknown_enum_name(self):
        raw = state_to_dict(mid_game().state)
        raw["phase"] = "NOT_A_PHASE"
        with self.assertRaises(CodecError):
            state_from_dict(raw)

    def test_missing_field(self):
        raw = state_to_dict(mid_game().state)
        del raw["units"][0]["hp"]
        with self.assertRaises(CodecError):
            state_from_dict(raw)

    def test_not_a_state(self):
        with self.assertRaises(CodecError):
            state_from_dict({"hello": 1})


class TestGameActionCodec(unittest.TestCase):
    def test_action_roundtrip(self):
        action = GameAction(1, 12, ActionKind.SKILL, unit_id=3, target_tile=40, target_unit="T2",
                            path=[1, 2], skill_id="thunder_shock", route="ace", choice_ids=["replace:tackle"])
        self.assertEqual(GameAction.from_dict(action.to_dict()), action)
        self.assertEqual(GameAction.from_dict(json.loads(json.dumps(action.to_dict()))), action)

    def test_sort_key_orders_deterministically(self):
        actions = [
            GameAction(0, 1, ActionKind.MOVE, unit_id=2, path=[5]),
            GameAction(0, 1, ActionKind.MOVE, unit_id=1, path=[6]),
            GameAction(0, 1, ActionKind.SCOUT, unit_id=1, target_tile=3),
            GameAction(0, 1, ActionKind.SCOUT, unit_id=1, target_tile=2),
            GameAction(0, 1, ActionKind.END),
        ]
        keys = [a.sort_key() for a in actions]
        self.assertEqual(len(set(map(str, keys))), len(keys))
        self.assertEqual(sorted(actions, key=GameAction.sort_key)[0].kind, ActionKind.MOVE)


if __name__ == "__main__":
    unittest.main()
