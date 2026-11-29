"""序列化与状态哈希（任务 1.1）。"""

import copy
import json
import random
import unittest

from nexus.core.actions import GameAction
from nexus.core.constants import tile_id
from nexus.core.engine.rules_engine import RulesEngine
from nexus.core.engine.serialization import (
    CodecError, clone, clone_generic, encode, encode_generic, state_from_dict, state_hash, state_to_dict)
from nexus.core.enums import ActionKind, ContentKind, Phase
from tests.helpers import Harness, duel, registry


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
        while h.state.phase != Phase.FINISHED and step < 240:   # 含强化选择与待选择阶段
            player = h.state.active_player
            legal = [a for a in h.legal(player) if a.kind != ActionKind.END]
            action = legal[step % len(legal)] if legal else h.action(player, ActionKind.END)
            result = h.engine.apply(action)
            if result.accepted:
                restored = state_from_dict(json.loads(json.dumps(state_to_dict(h.state))))
                self.assertEqual(state_hash(restored), result.state_hash, "第 %d 步存档往返后哈希变化" % step)
            step += 1
        self.assertGreater(step, 60)


class TestSaveInsideAChoicePhase(unittest.TestCase):
    """在"强化三选一 / 待选择"进行到一半时存档：读档出来的新引擎接着走，与原引擎走得一模一样。"""
    E3, F3, FAR = tile_id(4, 2), tile_id(5, 2), tile_id(8, 6)

    def _run_both(self, h, picks):
        """原引擎与"存档 → 读档"得到的新引擎各自依次提交 picks 里的选择，每一步的哈希都要相同。返回新引擎。"""
        restored = RulesEngine(h.registry, state_from_dict(json.loads(json.dumps(state_to_dict(h.state)))))
        self.assertEqual(restored.legal_commands(h.state.active_player), h.legal(h.state.active_player))
        for pick in picks:
            results = []
            for engine in (h.engine, restored):
                action = pick(engine.state)
                action.expected_revision = engine.state.revision
                results.append(engine.apply(action))
                self.assertTrue(results[-1].accepted, results[-1].error_code)
            self.assertEqual(results[1].state_hash, results[0].state_hash)
        self.assertEqual(state_to_dict(restored.state), state_to_dict(h.state))
        return restored

    def test_saved_between_the_two_augment_picks(self):
        h = Harness(5).arena()
        h.auto_choices = False
        h.set_round(1)
        h.pass_round()
        self.assertEqual(h.state.phase, Phase.AUGMENT_CHOICE)
        first, second = h.state.augment.candidates[0][0], h.state.augment.candidates[1][1]
        restored = self._run_both(h, [
            lambda s: GameAction(0, s.revision, ActionKind.CHOOSE, route="augment", choice_ids=[first]),
            lambda s: GameAction(1, s.revision, ActionKind.CHOOSE, route="augment", choice_ids=[second])])
        state = restored.state
        self.assertEqual((state.phase, state.augment), (Phase.ACTION, None))
        self.assertEqual([list(p.augments) for p in state.players], [[first], [second]])

    def test_saved_while_a_rift_choice_is_waiting(self):
        h, pika, foe = duel("pikachu", "squirtle", self.E3, self.FAR)
        h.auto_choices = False
        h.set_content(self.F3, ContentKind.RIFT)
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=self.F3))
        self.assertEqual(h.state.pending_choice.kind, "rift_augment")
        picked = h.state.pending_choice.context["candidates"][1]
        restored = self._run_both(h, [
            lambda s: GameAction(0, s.revision, ActionKind.CHOOSE, route="rift", choice_ids=[picked])])
        state = restored.state
        self.assertEqual((state.phase, state.pending_choice, list(state.players[0].augments)),
                         (Phase.ACTION, None, [picked]))

    def test_saved_while_a_momentum_move_is_waiting(self):
        h, pika, foe = duel("pikachu", "squirtle", self.E3, self.F3, red_hp=1)
        h.auto_choices = False
        h.set_ap(0, 10)
        h.add_augment(0, "battle_momentum")
        h.act_as(0, h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=self.F3))
        self.assertEqual(h.state.pending_choice.kind, "momentum_move")
        option = h.state.pending_choice.context["options"][-1]
        restored = self._run_both(h, [
            lambda s: GameAction(0, s.revision, ActionKind.CHOOSE, route="momentum", choice_ids=[str(option)])])
        state = restored.state
        self.assertEqual((state.phase, state.pending_choice, state.units[pika.id].position), (Phase.ACTION, None, option))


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

    def test_every_history_entry_hashes_the_state_after_its_whole_transaction(self):
        """历史里每一条的哈希 = 那次事务全部做完之后的状态：包括行动者的切换，以及随之自动执行的
        轮始 / 轮末事务。存档与回放的哈希链靠它——哈希曾算在切换行动者之前，读档后链就对不上。"""
        engine = RulesEngine.new_game(registry(), 3)
        picker = random.Random(11)
        switched = automatic = 0
        for _step in range(600):
            actor = engine.state.active_player
            entries = len(engine.state.history)
            result = engine.apply(picker.choice(engine.legal_commands(actor)))
            self.assertTrue(result.accepted)
            self.assertEqual(result.state_hash, state_hash(engine.state))
            self.assertEqual(engine.state.history[-1].hash, result.state_hash)
            switched += int(engine.state.active_player != actor)
            automatic += int(len(engine.state.history) > entries + 1)
            if engine.state.phase == Phase.FINISHED:
                break
        self.assertEqual(engine.state.phase, Phase.FINISHED)
        self.assertGreater(switched, 50)
        self.assertGreaterEqual(automatic, 11)      # 每个轮末 / 轮始都由引擎自动执行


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
