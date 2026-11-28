"""M3 验收（卡牌）：T22 满手抽卡 / 探索道具；另含 11 种卡各自的结算与弃牌转换。

资源回收、天气循环两个强化对卡牌的加成见 test_m3_augments.py。
"""

import unittest

from nexus.core.actions import ActionKind
from nexus.core.constants import tile_id
from nexus.core.data.registry import DataRegistry
from nexus.core.enums import CardKind, ContentKind, FieldKind, StatusKind, Weather
from nexus.core.systems import environment, status
from tests.helpers import duel

E2, E3, D3, E4, F3, G3 = tile_id(4, 1), tile_id(4, 2), tile_id(3, 2), tile_id(4, 3), tile_id(5, 2), tile_id(6, 2)
FAR = tile_id(8, 6)


def table(blue="pikachu", red_tile=FAR, ap=6):
    """干净场地：blue 站 E3，敌人在 red_tile；蓝方 AP 给足，轮到蓝方。"""
    h, unit, foe = duel(blue, "squirtle", E3, red_tile)
    h.set_ap(0, ap)
    h.set_ap(1, ap)
    return h, unit, foe


def play(h, unit, card, **kwargs):
    return h.action(0, ActionKind.PLAY_CARD, unit_id=None if unit is None else unit.id, card_instance_id=card,
                    **kwargs)


def convert(h, unit, card):
    return h.action(0, ActionKind.DISCARD_FOR_ENERGY, unit_id=unit.id, card_instance_id=card)


class TestT22HandLimit(unittest.TestCase):
    def test_a_full_hand_never_loses_cards_and_map_items_wait_in_place(self):
        h, pika, foe = table()
        player = h.state.players[0]
        while len(player.hand) < 5:
            h.give_card(0, "potion")
        smoke = h.give_card(0, "smoke_bomb")                              # 手牌 6 张，其中一张烟雾弹
        self.assertEqual(len(player.hand), 6)
        deck_top, deck_count = h.state.deck[-1], len(h.state.deck)
        self.assertEqual(h.preview_as(0, h.action(0, ActionKind.DRAW))["error_code"], "HAND_FULL")
        h.set_item(F3, "evolution_stone")
        instance = h.state.map_items[F3]
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual((h.state.tiles[F3].content_kind, h.state.tiles[F3].cleared, h.state.map_items[F3]),
                         (ContentKind.ITEM, False, instance))          # 道具留在格内
        self.assertEqual((len(player.hand), h.state.deck[-1], len(h.state.deck)), (6, deck_top, deck_count))
        self.assertEqual(h.events_of(0, "explored"), [{"unit_id": pika.id, "tile": F3, "content": "item",
                                                       "cleared": False, "kept": True}])
        intel = h.view(0)["tiles"][F3]["intel"]
        self.assertEqual((intel["level"], intel["kind"], intel["item"]), ("L3", "item", "evolution_stone"))
        self.assertEqual((h.events_of(1, "explored"), player.stats.items_found), ([], 0))
        h.pass_round()                                                   # 轮始免费抽牌：满手跳过（牌库是双方共用的，对手照常抽）
        self.assertEqual(len(player.hand), 6)
        h.set_actor(0)
        h.act(play(h, pika, smoke))                                      # 腾出一个手牌位
        h.act_as(0, h.action(0, ActionKind.EXPLORE, unit_id=pika.id, target_tile=F3))
        self.assertEqual((len(player.hand), h.state.tiles[F3].cleared, F3 in h.state.map_items), (6, True, False))
        self.assertEqual(h.view(0)["you"]["hand"][-1]["id"], "evolution_stone")
        self.assertEqual((player.stats.items_found, pika.xp), (1, 1))


class TestConsumables(unittest.TestCase):
    def test_potion_heals_three_hp(self):
        h, pika, foe = table(red_tile=F3)                                # 敌人相邻：看得见皮卡丘
        pika.hp = 3
        card = h.give_card(0, "potion")
        command = play(h, pika, card)
        self.assertEqual((h.preview_as(0, command)["ap"], h.preview_as(0, command)["preview"]["card"]), (1, "potion"))
        h.act_as(0, command)
        self.assertEqual((pika.hp, h.state.players[0].ap, pika.active_action_count), (6, 5, 1))   # 指定单位承担疲劳
        self.assertEqual((h.state.discard[-1], card in h.state.players[0].hand), (card, False))
        self.assertEqual(h.events_of(0, "hp_changed"), [{"unit_id": pika.id, "amount": 3, "heal": True, "cause": "card"}])
        self.assertIn("使用了「伤药」", h.texts_of(0)[1])
        self.assertEqual(h.events_of(1, "card_played"), [{"player": 0, "unit_id": pika.id}])   # 看得见：只知道用了道具
        self.assertIn("使用了道具", h.texts_of(1)[1])
        self.assertEqual(h.preview_as(0, play(h, pika, h.give_card(0, "potion")))["error_code"], "NO_VALID_TARGET")

    def test_energy_drink_restores_two_ep_up_to_the_cap(self):
        h, pika, foe = table()
        pika.ep = 1
        h.act_as(0, play(h, pika, h.give_card(0, "energy_drink")))
        self.assertEqual((pika.ep, h.state.players[0].ap), (3, 5))
        self.assertEqual(h.events_of(0, "ep_restored"), [{"unit_id": pika.id, "amount": 2, "reason": "card"}])
        self.assertEqual(h.preview_as(0, play(h, pika, h.give_card(0, "energy_drink")))["error_code"], "NO_VALID_TARGET")

    def test_smoke_bomb_covers_the_unit_tile_until_the_round_ends(self):
        h, pika, foe = table()
        h.act_as(0, play(h, pika, h.give_card(0, "smoke_bomb")))
        tile = h.state.tiles[E3]
        self.assertEqual((tile.field, tile.field_owner, tile.field_remaining), (FieldKind.SMOKE, 0, "round_end"))
        for player in (0, 1):
            self.assertEqual(h.events_of(player, "field_created"),
                             [{"tile": E3, "field": "smoke", "owner": 0, "remaining": "round_end"}])
        h.pass_round()
        self.assertEqual(h.state.tiles[E3].field, FieldKind.NONE)

    def test_scanner_raises_two_adjacent_tiles_by_one_level(self):
        h, pika, foe = table()
        h.set_content(F3, ContentKind.FRAGMENT)
        h.set_content(D3, ContentKind.EMPTY)
        scanner = h.give_card(0, "scanner")
        self.assertEqual(h.preview_as(0, play(h, pika, scanner))["error_code"], "ILLEGAL_TARGET")   # 没指定格
        for tiles, code in (([F3, D3, E2], "ILLEGAL_TARGET"), ([F3, F3], "ILLEGAL_TARGET"),
                            ([G3], "TARGET_OUT_OF_RANGE"), ([E2], "ALREADY_REVEALED")):
            self.assertEqual(h.preview_as(0, play(h, pika, scanner, payload={"scout_tiles": tiles}))["error_code"], code)
        h.act_as(0, play(h, pika, scanner, payload={"scout_tiles": [F3, D3]}))
        levels = [h.view(0)["tiles"][t]["intel"]["level"] for t in (F3, D3)]
        self.assertEqual(levels, ["L1", "L1"])
        self.assertEqual([e["tile"] for e in h.events_of(0, "scouted")], [F3, D3])
        self.assertEqual(h.events_of(1, "scouted"), [])                  # 私人情报
        self.assertEqual((h.state.players[0].ap, scanner in h.state.discard), (5, True))

    def test_sleeping_units_cannot_be_given_cards(self):
        h, pika, foe = table()
        status.apply(h.context(), pika, StatusKind.SLEEP)
        self.assertEqual(h.preview_as(0, play(h, pika, h.give_card(0, "potion")))["error_code"], "ILLEGAL_TARGET")


class TestWeatherCards(unittest.TestCase):
    def test_weather_cards_are_public_and_not_bound_to_a_unit(self):
        h, pika, foe = table()
        environment.set_field(h.context(), E4, FieldKind.FIRE)
        rain = h.give_card(0, "rain_dance")
        self.assertEqual(h.preview_as(0, play(h, pika, rain))["error_code"], "ILLEGAL_TARGET")   # 天气卡不指定单位
        h.act_as(0, play(h, None, rain))
        self.assertEqual((h.state.weather, h.state.weather_remaining, h.state.tiles[E4].field), (Weather.RAIN, 2, FieldKind.NONE))
        self.assertEqual((h.state.players[0].ap, pika.active_action_count), (4, 0))   # 不计疲劳
        self.assertEqual(h.events_of(0, "card_played"), [
            {"player": 0, "card": "rain_dance", "card_instance": rain, "name": "求雨", "unit_id": None,
             "kind": "weather"}])
        self.assertEqual(h.events_of(1, "card_played"), [{"player": 0, "card": "rain_dance", "kind": "weather"}])
        self.assertEqual(h.texts_of(1)[1], "蓝方 使用了「求雨」")
        h.act_as(0, play(h, None, h.give_card(0, "sunny_day")))
        self.assertEqual((h.state.weather, h.state.weather_remaining), (Weather.SUN, 2))


class TestDiscardConversion(unittest.TestCase):
    def test_discard_conversion_once_per_round_for_one_ep(self):
        h, pika, foe = table()
        pika.ep = 1
        card = h.give_card(0, "rain_dance")
        command = convert(h, pika, card)
        self.assertEqual((h.preview_as(0, command)["ap"], h.preview_as(0, command)["preview"]["ep_gain"]), (1, 1))
        h.act_as(0, command)
        self.assertEqual((pika.ep, h.state.weather, pika.active_action_count), (2, Weather.NONE, 1))
        self.assertEqual((h.state.discard[-1], h.state.players[0].discard_used), (card, True))
        self.assertEqual(h.events_of(0, "card_discarded"),
                         [{"player": 0, "card_instance": card, "card": "rain_dance", "reason": "convert"}])
        self.assertEqual(h.events_of(1, "card_discarded"), [])
        self.assertEqual(h.preview_as(0, convert(h, pika, h.give_card(0, "potion")))["error_code"],
                         "ALREADY_USED_THIS_ROUND")
        h.pass_round()                                                   # 每轮一次：下一轮又可以
        pika.ep = 1
        self.assertTrue(h.preview_as(0, convert(h, pika, h.give_card(0, "potion")))["accepted"])
        pika.ep = pika.max_ep
        self.assertEqual(h.preview_as(0, convert(h, pika, h.give_card(0, "potion")))["error_code"], "NO_VALID_TARGET")

        del h.state.players[0].hand[2:]                                  # 夹具发牌不受手牌上限约束：先腾出空间
        h.pass_round()
        pika.ep = 1
        stone = h.give_card(0, "evolution_stone")                        # 不能直接"使用"的牌也能弃，且不触发任何效果
        h.act_as(0, convert(h, pika, stone))
        self.assertEqual((pika.ep, h.state.discard[-1], stone in h.state.players[0].hand, pika.xp),
                         (2, stone, False, 0))


class TestEveryCardRuns(unittest.TestCase):
    """T39：11 种卡都能通过各自的行动执行（进化石走 EVOLVE，学习机走 LEARN）。"""

    def test_every_card_in_the_data_is_playable(self):
        registry = DataRegistry.load()
        h, pika, foe = table(ap=30)
        other = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, E2)
        pika.hp, pika.ep, pika.xp = 1, 0, 2
        h.set_content(F3, ContentKind.FRAGMENT)
        replace = {"tm_energy_ball": ["replace:quick_attack"], "tm_protect": ["replace:agility"]}
        for card_id in sorted(registry.cards):
            kind = registry.cards[card_id].kind
            instance = h.give_card(0, card_id)
            if kind == CardKind.STONE:                                    # 进化石：EVOLVE
                command = h.action(0, ActionKind.EVOLVE, unit_id=pika.id, route="raichu", card_instance_id=instance)
            elif kind == CardKind.WEATHER:                                 # 天气卡：不指定单位
                command = play(h, None, instance)
            elif kind == CardKind.TM:                                     # 学习机：LEARN
                command = h.action(0, ActionKind.LEARN, unit_id=pika.id, card_instance_id=instance,
                                   choice_ids=replace.get(card_id, []))
            elif card_id == "eviolite":                                   # 辉石：给还能进化的另一只装备
                command = play(h, other, instance)
            else:
                command = play(h, pika, instance, payload={"scout_tiles": [F3]})
            before = len(h.state.discard)
            h.act_as(0, command)
            self.assertEqual((len(h.state.discard), instance in h.state.players[0].hand), (before + 1, False), card_id)
        self.assertEqual((pika.species_id, pika.hp, pika.ep, pika.skills), (
            "raichu", 6, 2, ["thunder_shock", "thunderbolt", "energy_ball", "protect"]))   # 4 → 6：进化 +2
        self.assertEqual((other.eviolite, other.max_hp, h.state.weather), (True, 9, Weather.SUN))
        self.assertEqual([h.view(0)["tiles"][t]["intel"]["level"] for t in (F3,)], ["L1"])


if __name__ == "__main__":
    unittest.main()
