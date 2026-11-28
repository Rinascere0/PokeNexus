"""M2 事件可见性（设计 04A §6 的事件表）与随机对局回归。

- 视野外的施法者、被击中后的暴露、可见单位的异常、格清理的公开：双方各自能看到什么
- 渲染与投影是只读的：看完之后状态哈希与 RNG 分毫不变
- 随机完整对局：每一条真值事件都为双方各渲染一次，并对照真值检查没有多给
"""

import importlib.util
import os
import unittest

from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ActionKind, ContentKind, StatusKind
from nexus.core.events import ViewerEvent
from tests.helpers import duel

C3, D3, E3, F3, H3 = tile_id(2, 2), tile_id(3, 2), tile_id(4, 2), tile_id(5, 2), tile_id(7, 2)


def skill(h, unit, skill_id, tile=None, **extra):
    return h.action(0, ActionKind.SKILL, unit_id=unit.id, skill_id=skill_id, target_tile=tile, **extra)


def record_of(h, viewer, unit):
    """viewer 眼中敌方单位 unit 的档案；从未打过照面则没有令牌，返回 None。"""
    token = h.state.players[viewer].token_by_unit.get(unit.id)
    if token is None:
        return None
    return next((e for e in h.view(viewer)["enemy_units"] if e["token"] == token), None)


class TestEventVisibility(unittest.TestCase):
    def test_caster_out_of_sight_leaves_no_trace_for_the_opponent(self):
        h, pika, squirt = duel("pikachu", "squirtle", C3, H3)          # 相距 5：互相看不见
        self.assertEqual(h.view(1)["enemy_units"], [])

        h.act(skill(h, pika, "thunder_shock", E3))                      # 朝空地放了个电击

        self.assertEqual([ev.kind for ev in h.engine.events_for(1)], ["action_started"])   # 只有"蓝方：技能"
        self.assertEqual(h.view(1)["enemy_units"], [])
        self.assertIn("电击", " ".join(h.texts_of(0)))

    def test_being_struck_reveals_the_caster_even_from_out_of_vision(self):
        h, pika, squirt = duel("pikachu", "squirtle", C3, F3)          # 相距 3：超出双方的视野 2
        self.assertEqual(record_of(h, 1, pika), None)

        h.act(skill(h, pika, "thunder_shock", F3))                     # 直线技能可以打未知格

        self.assertEqual((squirt.hp, squirt.has_status(StatusKind.ELECTRIFIED)), (6, True))
        seen = record_of(h, 1, pika)                                   # 被击中方得知施法者的身份与位置
        self.assertEqual((seen["name"], seen["species_known"], seen["visible"], seen["position"], seen["last_position"]),
                         ("皮卡丘", True, False, None, C3))
        launched = h.events_of(1, "attack_launched")[0]
        self.assertEqual((launched["name"], launched["origin"]), ("电击", C3))
        self.assertNotIn("tiles", launched)
        self.assertTrue(any("电击" in text and "C3" in text for text in h.texts_of(1)))
        self.assertEqual(h.events_of(1, "status_applied")[0]["status"], "electrified")   # 自己单位的异常总是知道
        self.assertEqual(h.events_of(0, "status_applied"), [])         # 看不见的敌人有没有异常：不知道

    def test_statuses_of_a_visible_enemy_are_public_hidden_ones_are_not(self):
        h, riolu, squirt = duel("riolu", "squirtle", E3, F3)           # 相邻：互相可见
        h.act(skill(h, riolu, "detect"))
        self.assertEqual(record_of(h, 1, riolu)["statuses"], [{"kind": "protect", "remaining": 1}])
        self.assertEqual([d["status"] for d in h.events_of(1, "status_applied")], ["protect"])
        self.assertNotIn("source_unit_id", h.events_of(1, "status_applied")[0])

        h, riolu, squirt = duel("riolu", "squirtle", C3, F3)           # 相距 3：看不见
        h.act(skill(h, riolu, "detect"))
        self.assertEqual(record_of(h, 1, riolu), None)
        self.assertEqual(h.events_of(1, "status_applied"), [])

    def test_clearing_a_tile_is_public_but_what_was_on_it_is_not(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        h.set_item(D3, "potion")

        h.act(h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=D3))

        self.assertEqual(h.events_of(0, "tile_cleared")[0]["content"], "item")
        self.assertEqual(h.events_of(1, "tile_cleared"), [{"tile": D3, "cleared": True}])
        self.assertTrue(any("已被清理" in text for text in h.texts_of(1)))
        self.assertFalse(any("道具" in text for text in h.texts_of(1)))

    def test_rendering_and_projection_never_mutate_state(self):
        h, pika, squirt = duel("pikachu", "squirtle", E3, F3)
        h.set_content(D3, ContentKind.VOLTORB)
        h.act(skill(h, pika, "thunder_shock", F3))
        before = state_hash(h.state)
        rng_before = (h.state.rng.state, h.state.rng.inc)

        for viewer in (0, 1):
            h.engine.events_for(viewer)
            h.view(viewer)
            h.legal(viewer)

        self.assertEqual((state_hash(h.state), (h.state.rng.state, h.state.rng.inc)), (before, rng_before))


def _load_smoke_tool():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "tools", "random_smoke.py")
    spec = importlib.util.spec_from_file_location("random_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRandomGamesLeakNothing(unittest.TestCase):
    """随机走完若干整局；每一步之后把全部真值事件为双方各渲染一次，对照真值检查可见性。

    实现放在 ``tools/random_smoke.py``，与手动冒烟（可以跑几百局）共用同一份检查。
    """

    def test_random_full_games_render_every_event_for_both_players_without_leaks(self):
        smoke = _load_smoke_tool()
        registry = DataRegistry.load()
        for seed in (2, 9, 31):
            with self.subTest(seed=seed):
                engine, steps, problems = smoke.play_random_game(registry, seed)
                self.assertEqual(problems[:5], [])
                self.assertLess(steps, 3000)
                self.assertEqual(engine.state.phase.name, "FINISHED")

    def test_the_checker_itself_notices_a_leak(self):
        """检查器不能是摆设：让渲染不过滤，它必须报出问题。"""
        smoke = _load_smoke_tool()
        h, pika, squirt = duel("pikachu", "squirtle", E3, H3)          # 对方看不见施法者
        h.set_content(D3, ContentKind.VOLTORB)
        h.act(h.action(0, ActionKind.BASIC_ATTACK, unit_id=pika.id, target_tile=D3))
        self.assertEqual(smoke.find_leaks(h.engine, 1), [])            # 正常渲染：对方什么都没多看到

        def unfiltered(state, registry, viewer, raw):
            return ViewerEvent(raw.kind, "", dict(raw.data))

        original, smoke._render = smoke._render, unfiltered
        try:
            leaked = [problem[0] for problem in smoke.find_leaks(h.engine, 1)]
        finally:
            smoke._render = original
        self.assertIn("trap_triggered", leaked)                        # 陷阱身份
        self.assertIn("tile_cleared", leaked)                          # 格里原来是什么
