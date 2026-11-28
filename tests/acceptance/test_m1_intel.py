"""M1 验收（情报）：T08 隐藏敌人碰撞、T09 成对状态对照、T10 探索己方休眠、T11 探索敌方休眠。"""

import unittest

from nexus.core.constants import tile_id
from nexus.core.engine.serialization import state_hash
from nexus.core.enums import ActionKind, ContentKind, ContributionKind, Terrain, UnitLife
from nexus.core.systems import visibility
from tests.helpers import Harness

E2, E3, F3, G3, H3 = tile_id(4, 1), tile_id(4, 2), tile_id(5, 2), tile_id(6, 2), tile_id(7, 2)
E4 = tile_id(4, 3)
BLUE_TEAM = ["pikachu", "eevee", "pidgey", "gastly", "squirtle"]
RED_TEAM = ["snorlax", "riolu", "bulbasaur", "magikarp", "ralts"]


def arena(seed=1, blue=BLUE_TEAM, red=RED_TEAM):
    return Harness(seed).arena({0: list(blue), 1: list(red)})


def pika_at_e3(h):
    return h.set_active(h.unit(0, "pikachu").id, E3)


class TestT08HiddenCollision(unittest.TestCase):
    def test_T08_known_clear_path_with_hidden_enemy(self):
        h = arena()
        pika = pika_at_e3(h)
        h.state.tiles[G3].terrain = Terrain.GRASS             # 草丛：可以隐藏位置
        snorlax = h.set_active(h.unit(1, "snorlax").id, G3)
        visibility.recompute_all(h.state, h.registry.ruleset.vision_range)
        # 蓝方视角：G3 是已清理的草丛，看不到里面有单位
        self.assertTrue(h.view(0)["tiles"][G3]["cleared"])
        self.assertIsNone(h.view(0)["tiles"][G3]["occupant"])
        before = h.dumps(h.view(0))
        action = h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3, G3, H3])
        self.assertTrue(h.engine.validate_action(action).accepted)
        result = h.act(action)
        self.assertEqual((pika.position, h.state.players[0].ap), (F3, 5))     # 停在前一格，费用照扣
        self.assertIn("撞见", " ".join(e.text for e in result.events))
        # 碰撞后双方都知道对方是谁、在哪里
        blue_view, red_view = h.view(0), h.view(1)
        self.assertEqual(blue_view["tiles"][G3]["occupant"], blue_view["enemy_units"][0]["token"])
        enemy = blue_view["enemy_units"][0]
        self.assertTrue(enemy["visible"] and enemy["species_known"])
        self.assertEqual((enemy["species_id"], enemy["position"]), ("snorlax", G3))
        self.assertEqual(red_view["tiles"][F3]["occupant"], red_view["enemy_units"][0]["token"])
        self.assertEqual((red_view["enemy_units"][0]["species_known"], red_view["enemy_units"][0]["position"]),
                         (True, F3))
        self.assertNotEqual(before, h.dumps(blue_view))
        self.assertEqual(snorlax.position, G3)


class TestT09PairwiseIsolation(unittest.TestCase):
    """只交换两个未知格的真实内容：探索之前，双方的投影、合法命令、预览、错误码必须完全一致。"""

    LEFT, RIGHT = E4, E2

    def build(self, variant, seed=21):
        h = arena(seed)
        pika_at_e3(h)
        first, second = ("item", "voltorb") if variant == "A" else ("voltorb", "item")
        for tile, content in ((self.LEFT, first), (self.RIGHT, second)):
            if content == "item":
                h.set_item(tile, "potion")
            else:
                h.set_content(tile, ContentKind.VOLTORB)
        visibility.recompute_all(h.state, h.registry.ruleset.vision_range)
        return h

    def probes(self, h):
        pika = h.unit(0, "pikachu")
        actions = []
        for tile in (self.LEFT, self.RIGHT):
            actions.append(h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=tile))
            actions.append(h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=tile))
            actions.append(h.action(0, ActionKind.AWAKEN, unit_id=pika.id, target_tile=tile))
        actions.append(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[F3, G3]))
        actions.append(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[self.LEFT]))
        actions.append(h.action(0, ActionKind.MOVE, unit_id=pika.id, path=[self.RIGHT]))
        actions.append(h.action(0, ActionKind.CHARGE, unit_id=pika.id))
        return actions

    def assert_same_playerFacing(self, first, second):
        for player in (0, 1):
            self.assertEqual(first.dumps(first.view(player)), second.dumps(second.view(player)))
            self.assertEqual([a.to_dict() for a in first.legal(player)],
                             [a.to_dict() for a in second.legal(player)])
        for action in self.probes(first):
            self.assertEqual(first.engine.preview(0, action), second.engine.preview(0, action))
        # 真值确实不同（否则这个对照没有意义）
        self.assertNotEqual(state_hash(first.state), state_hash(second.state))

    def test_T09_swapping_unknown_contents_changes_nothing_player_facing(self):
        left, right = self.build("A"), self.build("B")
        self.assert_same_playerFacing(left, right)

    def test_T09_queries_consume_no_rng_and_do_not_mutate(self):
        h = self.build("A")
        before = (state_hash(h.state), h.state.rng.state, h.state.revision)
        for player in (0, 1):
            h.view(player)
            h.legal(player)
        for action in self.probes(h):
            h.engine.preview(0, action)
            h.engine.validate_action(action)
        self.assertEqual((state_hash(h.state), h.state.rng.state, h.state.revision), before)

    def test_T09_after_same_action_only_actor_views_diverge(self):
        left, right = self.build("A"), self.build("B")
        action_tile = self.LEFT
        for h in (left, right):
            pika = h.unit(0, "pikachu")
            result = h.engine.apply(h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=action_tile))
            self.assertTrue(result.accepted)
        # 行动者学到了不同的东西（一边是物资线索，一边是电磁线索）
        self.assertEqual(left.view(0)["tiles"][action_tile]["intel"]["clue"], "item")
        self.assertEqual(right.view(0)["tiles"][action_tile]["intel"]["clue"], "electric")
        self.assertNotEqual(left.dumps(left.view(0)), right.dumps(right.view(0)))
        # 对手仍然一无所知：红方投影里这两个格没有任何情报，合法命令也完全一致
        for h in (left, right):
            view = h.view(1)
            self.assertIsNone(view["tiles"][self.LEFT]["intel"])
            self.assertIsNone(view["tiles"][self.RIGHT]["intel"])
        self.assertEqual(left.dumps(left.view(1)), right.dumps(right.view(1)))
        self.assertEqual([a.to_dict() for a in left.legal(1)], [a.to_dict() for a in right.legal(1)])

    def test_T09_swapping_dormant_partners(self):
        def build(first_blue_at_left):
            h = arena(seed=33)
            pika_at_e3(h)
            blue_eevee, red_riolu = h.unit(0, "eevee"), h.unit(1, "riolu")
            blue_eevee.located = False
            red_riolu.located = False
            if first_blue_at_left:
                h.set_dormant(blue_eevee.id, self.LEFT)
                h.set_dormant(red_riolu.id, self.RIGHT)
            else:
                h.set_dormant(blue_eevee.id, self.RIGHT)
                h.set_dormant(red_riolu.id, self.LEFT)
            blue_eevee.located = False
            red_riolu.located = False
            visibility.recompute_all(h.state, h.registry.ruleset.vision_range)
            return h
        left, right = build(True), build(False)
        self.assert_same_playerFacing(left, right)
        # 各自的未定位伙伴在自己的投影里都没有位置
        for h in (left, right):
            for player, species in ((0, "eevee"), (1, "riolu")):
                entry = next(u for u in h.view(player)["own_units"] if u["species_id"] == species)
                self.assertEqual((entry["position"], entry["located"]), (None, False))


class TestT10ExploreOwnDormant(unittest.TestCase):
    def test_T10_explore_own_dormant_partner(self):
        h = arena()
        pika = pika_at_e3(h)
        eevee = h.set_dormant(h.unit(0, "eevee").id, E4)
        eevee.located = False
        h.act(h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E4))
        self.assertEqual((eevee.life, eevee.ep, eevee.position), (UnitLife.ACTIVE, 2, E4))
        self.assertEqual(h.state.tiles[E4].occupant_id, eevee.id)
        self.assertTrue(h.state.tiles[E4].cleared)
        self.assertEqual((pika.xp, pika.rp), (1, 1))               # 奖励给执行者
        self.assertTrue(pika.contributions & int(ContributionKind.EXPLORE))
        self.assertEqual((eevee.xp, eevee.rp), (0, 0))             # 不给被唤醒者
        self.assertIn(eevee.id, h.state.players[0].found_partners)
        self.assertEqual(h.state.players[0].ap, 5)
        # 再唤醒一次同一个伙伴不会重复给奖励
        h.act(h.action(1, ActionKind.END))
        h.set_dormant(eevee.id, E2)
        h.act(h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E2))
        self.assertEqual((pika.xp, pika.rp), (1, 1))

    def test_T10_wake_action_equals_explore(self):
        h = arena()
        pika = pika_at_e3(h)
        eevee = h.set_dormant(h.unit(0, "eevee").id, E4)
        eevee.located = True                                         # 已定位的己方休眠伙伴可以被主动唤醒
        h.act(h.action(0, ActionKind.AWAKEN, unit_id=pika.id, target_tile=E4))
        self.assertEqual((eevee.life, eevee.ep, pika.xp, pika.rp), (UnitLife.ACTIVE, 2, 1, 1))


class TestT11ExploreEnemyDormant(unittest.TestCase):
    def test_T11_explore_enemy_dormant_partner(self):
        h = arena()
        pika = pika_at_e3(h)
        snorlax = h.set_dormant(h.unit(1, "snorlax").id, E4)
        snorlax.located = False
        result = h.act(h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=E4))
        self.assertEqual(snorlax.life, UnitLife.DORMANT)             # 仍然休眠
        self.assertEqual(snorlax.hp, snorlax.max_hp)                 # 无伤害
        self.assertEqual(h.state.tiles[E4].content_kind, ContentKind.DORMANT_UNIT)
        self.assertFalse(h.state.tiles[E4].cleared)
        self.assertEqual((pika.xp, pika.rp), (0, 0))                 # 不是己方伙伴，没有发现奖励
        # 非对称情报：探索者得 L3；敌方拥有者只知道自己的伙伴在哪、被谁从哪个方向探到
        blue = h.view(0)
        self.assertEqual(blue["tiles"][E4]["intel"]["level"], "L3")
        enemy = next(e for e in blue["enemy_units"]
                      if e["token"] == blue["tiles"][E4]["intel"]["unit_token"])
        self.assertEqual((enemy["species_known"], enemy["species_id"], enemy["stats"]["hp"]),
                         (True, "snorlax", snorlax.max_hp))
        self.assertEqual(h.unit_by_id(snorlax.id).located, True)
        red_own = next(u for u in h.view(1)["own_units"] if u["species_id"] == "snorlax")
        self.assertEqual(red_own["position"], E4)
        self.assertIn("被探测", " ".join(e.text for e in h.engine.events_for(1)))
        self.assertIn("敌方休眠单位", " ".join(e.text for e in result.events))
        # 不能唤醒敌方的休眠单位；该格已经 L3，也不能再侦察
        h.act(h.action(1, ActionKind.END))
        self.assertEqual(h.try_act(h.action(0, ActionKind.AWAKEN, unit_id=pika.id, target_tile=E4)).error_code,
                         "ILLEGAL_TARGET")
        self.assertEqual(h.try_act(h.action(0, ActionKind.SCOUT, unit_id=pika.id, target_tile=E4)).error_code,
                         "ALREADY_REVEALED")


if __name__ == "__main__":
    unittest.main()
