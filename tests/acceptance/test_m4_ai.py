"""规则 AI（M4）：各阶段的策略、评分优先级、确定性，以及"只看投影"。

整局的"无非法命令、12 轮内终局"在 ``test_m4_app.py``（T36，经对局控制器跑 100 局）。
"""

import json
import unittest

from nexus.ai import phases
from nexus.ai.base import AgentContext
from nexus.ai.rule_agent import RuleAgent
from nexus.ai.weights import REQUIRED, Weights, WeightsError
from nexus.core.actions import ActionKind
from nexus.core.constants import manhattan, tile_id
from nexus.core.engine.rules_engine import RulesEngine
from nexus.core.enums import ContentKind, Phase, VictoryRoute
from nexus.core.model_game import Declaration
from tests.helpers import Harness, duel, registry

D3, E3, E4, F3 = tile_id(3, 2), tile_id(4, 2), tile_id(4, 3), tile_id(5, 2)
E2, E5, G5, E7 = tile_id(4, 1), tile_id(4, 4), tile_id(6, 4), tile_id(4, 6)
FAR = tile_id(8, 6)
AGENT = RuleAgent()


def context(h, player=0) -> AgentContext:
    return AgentContext(h.view(player), h.registry, h.engine.command_options(player))


def only_unit(h, unit) -> None:
    """让 unit 成为主人唯一激活的单位：其余激活单位回到板凳席（真值直改，只给测试用）。"""
    bench = {0: tile_id(1, 0), 1: tile_id(1, 8)}                 # 板凳席上空出来的那一格（B1 / B9）
    for other in [u for u in h.state.units if u.owner == unit.owner and u.is_active and u.id != unit.id]:
        h.set_dormant(other.id, bench[unit.owner])
    h.refresh_vision()


def play_setup(seed):
    """用 AI 走完选秀与部署。返回 (engine, 每一步的命令)。"""
    engine = RulesEngine.new_game(registry(), seed)
    done = []
    while engine.state.phase in (Phase.DRAFT, Phase.DEPLOY):
        player = engine.state.active_player
        action = AGENT.decide(AgentContext(engine.view_for(player), registry(), engine.command_options(player)))
        result = engine.apply(action)
        assert result.accepted, (action, result.error_code)
        done.append(action)
    return engine, done


class TestWeights(unittest.TestCase):
    def test_the_file_carries_the_design_table_and_refuses_incomplete_files(self):
        weights = Weights.load()
        self.assertEqual([weights.declare, weights.block_declaration, weights.kill, weights.damage, weights.heal],
                         [1000, 500, 80, 8, 5])
        self.assertEqual([weights.awaken, weights.relic, weights.step, weights.ap, weights.trap_risk],
                         [35, 30, 3, -5, -10])
        tables = ("home_contents", "clue_likelihood", "status_value", "card_keep_value")
        raw = dict((key, weights.table(key) if key in tables else getattr(weights, key)) for key in REQUIRED)
        self.assertEqual(Weights(raw).survival, weights.survival)               # 完整的一份能原样读回
        with self.assertRaises(WeightsError):
            Weights({"scale": 10})
        with self.assertRaises(WeightsError):
            Weights(dict(raw, kill="80"))                      # 类型不对
        with self.assertRaises(WeightsError):
            Weights(dict(raw, home_contents={"item": 4}))      # 表里缺项


class TestDraft(unittest.TestCase):
    def test_a_card_is_valued_by_its_panel_skills_and_room_to_evolve(self):
        defs = registry()
        # 皮卡丘 6/2/0/3：HP 6 + 3×ATK 6 + MOV 3；电击威力 1 → 3×(1+1)；直线射程 3；能进化
        self.assertEqual(phases.species_value(defs, "pikachu"), 6 + 6 + 3 + 6 + 3 + 4)
        # 卡比兽 12/2/1/1：HP 12 + 3×ATK 6 + 2×ARM 2 + MOV 1；重压威力 1；周围 1 不算远程；不能进化
        self.assertEqual(phases.species_value(defs, "snorlax"), 12 + 6 + 2 + 1 + 6)
        self.assertGreater(phases.species_value(defs, "raichu"), phases.species_value(defs, "pikachu"))

    def test_a_hidden_card_is_read_from_what_is_left_of_the_public_pool(self):
        defs = registry()
        hidden = {"species_id": None, "is_open": False, "role": "speed", "types": ["electric"], "movement": "land"}
        shown = [{"species_id": sid, "is_open": True} for sid in defs.base_species_ids if sid != "pikachu"]
        # 12 只基础宝可梦各出现一次：其余 11 张都是明牌时，这张"电 / 速度 / 陆行"的暗牌只能是皮卡丘
        self.assertEqual(phases.slot_value(defs, [hidden] + shown, hidden), phases.species_value(defs, "pikachu"))
        every_open = [{"species_id": sid, "is_open": True} for sid in defs.base_species_ids]
        self.assertEqual(phases.slot_value(defs, [hidden] + every_open, hidden), 16.0)   # 池里对不上：按定位取先验

    def test_every_pick_is_legal_and_the_same_seed_deals_the_same_rosters(self):
        engine, commands = play_setup(7)
        picks = [a for a in commands if a.kind == ActionKind.DRAFT_PICK]
        self.assertEqual(sorted(a.payload["slot"] for a in picks), list(range(12)))     # 12 张各被拿一次
        self.assertEqual([a.actor_player for a in picks], list(registry().ruleset.draft_order))
        rosters = [[engine.state.units[slot].species_id for slot in p.roster_ids] for p in engine.state.players]
        self.assertEqual(rosters, [["onix", "pidgey", "charmander", "gastly", "snorlax", "magikarp"],
                                   ["squirtle", "bulbasaur", "pikachu", "riolu", "ralts", "eevee"]])
        again, _ = play_setup(7)
        self.assertEqual([u.species_id for u in again.state.units], [u.species_id for u in engine.state.units])
        self.assertEqual([(s.owner, s.pick_index) for s in again.state.draft.slots],
                         [(s.owner, s.pick_index) for s in engine.state.draft.slots])


class TestDeploy(unittest.TestCase):
    def test_the_ambush_partner_is_placed_beside_the_start(self):
        """起点取离中央遗迹近、周围暗格多的那一格；潜伏伙伴紧挨起点（唤醒只要 1 AP，不用绕路）。"""
        for seed in range(1, 9):
            engine, commands = play_setup(seed)
            deploys = [a for a in commands if a.kind == ActionKind.DEPLOY]
            self.assertEqual([a.actor_player for a in deploys], [1, 0])            # 部署阶段玩家 1 先提交
            for action in deploys:
                payload = action.payload
                self.assertEqual(manhattan(payload["initial_tile"], payload["ambush_tile"]), 1)
            home = {0: (E2, tile_id(3, 1)), 1: (tile_id(4, 7), tile_id(3, 7))}   # E2 / D2 与 E8 / D8
            for action in deploys:
                self.assertEqual((action.payload["initial_tile"], action.payload["ambush_tile"]),
                                 home[action.actor_player])


class TestActionScoring(unittest.TestCase):
    def test_it_attacks_the_revealed_enemy_with_its_strongest_skill(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, F3)
        action = AGENT.decide(context(h))
        self.assertEqual((action.kind, action.unit_id, action.skill_id, action.target_tile),
                         (ActionKind.SKILL, pika.id, "thunder_shock", F3))
        # 3 点伤害 24 分 + 感电 4 分 − 被反击的风险 6 分（8 × 最低 1 点 × 0.75）；2 AP、1 EP
        self.assertEqual(AGENT.ranked(context(h))[0][0], (24 + 4 - 6 - 10 - 1) * 10)

    def test_a_lethal_hit_outranks_the_rest(self):
        h, pika, foe = duel("pikachu", "squirtle", E3, F3, red_hp=3)
        action = AGENT.decide(context(h))
        self.assertEqual((action.kind, action.skill_id), (ActionKind.SKILL, "thunder_shock"))
        self.assertEqual(AGENT.ranked(context(h))[0][0], (24 + 4 + 80 - 10 - 1) * 10)   # 击倒 80，不会被反击

    def test_a_unit_that_can_be_knocked_out_next_turn_retreats(self):
        h, pika, foe = duel("pikachu", "snorlax", E3, F3)
        h.state.units[pika.id].hp = 2                             # 重压一下 3 点：挨着卡比兽站必被击倒
        action = AGENT.decide(context(h))
        self.assertEqual((action.kind, action.unit_id), (ActionKind.MOVE, pika.id))
        self.assertGreaterEqual(manhattan(action.path[-1], F3), 4)   # 退出它下一轮够得着的范围（MOV 1 + 射程 1 + 余量 1）

    def test_it_never_attacks_an_unknown_tile_on_speculation(self):
        h, pika, foe = duel("pikachu", "eevee", E3, FAR)
        for tile in (D3, E2, E4, F3):
            h.set_content(tile, ContentKind.EMPTY)                 # 相邻四格都是"不知道里面是什么"的暗格
        only_unit(h, pika)
        ctx = context(h)
        speculative = [score for score, option in AGENT.ranked(ctx)
                       if option.action.kind == ActionKind.BASIC_ATTACK]
        self.assertEqual(len(speculative), 4)
        self.assertTrue(all(score < 0 for score in speculative), speculative)   # 可能打爆道具、踩中雷电球
        self.assertNotEqual(AGENT.decide(ctx).kind, ActionKind.BASIC_ATTACK)

    def test_standing_beside_the_enemy_ace_cancels_its_declaration(self):
        h, pika, foe = duel("pikachu", "squirtle", E7, G5)
        h.state.tiles[E5].claim_owner = 1
        h.state.players[1].declaration = Declaration(VictoryRoute.ACE, h.state.round, foe.id, E5)
        action = AGENT.decide(context(h))
        self.assertEqual((action.kind, action.unit_id), (ActionKind.MOVE, pika.id))
        self.assertLessEqual(manhattan(action.path[-1], E5), 1)   # 站到王牌所在遗迹的旁边（或上面）

    def test_leftover_ap_goes_to_a_fatigued_explore_instead_of_being_dropped(self):
        h, pika, foe = duel("pikachu", "eevee", E3, FAR)
        for tile in (D3, E2, E4, F3):
            h.set_content(tile, ContentKind.EMPTY)
        only_unit(h, pika)
        h.state.players[0].hand = []
        h.state.units[pika.id].active_action_count = 2             # 本轮已行动两次：之后每次 +1 AP
        h.set_ap(0, 2)
        ctx = context(h)
        ranked = AGENT.ranked(ctx)
        self.assertEqual(ranked[0][1].action.kind, ActionKind.END)   # 按正价算，什么都不划算
        action = AGENT.decide(ctx)
        self.assertIn(action.kind, (ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE))   # 探索的期望收益为正
        self.assertEqual(action.unit_id, pika.id)

    def test_it_ends_the_round_when_nothing_is_left(self):
        h, pika, foe = duel("pikachu", "eevee", E3, FAR)
        only_unit(h, pika)
        h.state.players[0].hand = []
        h.state.deck = []
        h.state.units[pika.id].active_action_count = 2
        h.set_ap(0, 1)                                               # 疲劳后的行动要 2 AP：付不起了
        self.assertEqual([o.action.kind for o in context(h).options], [ActionKind.END])
        self.assertEqual(AGENT.decide(context(h)).kind, ActionKind.END)


class TestDeterminism(unittest.TestCase):
    def test_the_decision_depends_only_on_the_view_as_plain_data(self):
        engine = RulesEngine.new_game(registry(), 11)
        checked = 0
        while engine.state.phase != Phase.FINISHED and checked < 30:
            player = engine.state.active_player
            view = engine.view_for(player)
            options = engine.command_options(player)
            first = AGENT.decide(AgentContext(view, registry(), options))
            # 同一份投影经过 JSON 往返（只剩纯数据、没有任何对象身份）→ 同一个决定；再决定一次也一样
            plain = AgentContext(json.loads(json.dumps(view)), registry(), options)
            self.assertEqual(AGENT.decide(plain).to_dict(), first.to_dict())
            self.assertEqual(AGENT.decide(AgentContext(view, registry(), options)).to_dict(), first.to_dict())
            self.assertIn(first.to_dict(), [o.action.to_dict() for o in options])
            self.assertTrue(engine.apply(first).accepted)
            checked += 1
        self.assertEqual(checked, 30)

    def test_changing_what_the_player_cannot_see_does_not_change_the_decision(self):
        h = Harness(4).start()                                    # 真实开局：棋盘大部分还是暗格
        before = AGENT.decide(context(h)).to_dict()
        before_view = h.dumps(h.view(0))
        unseen = [t for t in range(81) if not h.state.tiles[t].cleared
                  and h.state.tiles[t].content_kind not in (ContentKind.NONE, ContentKind.DORMANT_UNIT)
                  and t not in h.state.players[0].tile_intel]
        self.assertGreaterEqual(len(unseen), 2)
        left, right = unseen[0], unseen[1]
        tiles = h.state.tiles
        kinds = (tiles[left].content_kind, tiles[right].content_kind)
        payloads = (tiles[left].content_payload, tiles[right].content_payload)
        tiles[left].set_content(kinds[1], payloads[1])              # 交换两个蓝方看不见的格的内容
        tiles[right].set_content(kinds[0], payloads[0])
        h.state.players[1].fragments += 3                           # 对手的私有资源也变了
        self.assertEqual(h.dumps(h.view(0)), before_view)           # 蓝方眼前的一切都没变
        self.assertEqual(AGENT.decide(context(h)).to_dict(), before)


class TestChoices(unittest.TestCase):
    def test_the_augment_with_the_highest_fixed_value_is_taken(self):
        h = Harness(2)
        h.auto_choices = False
        h.start()
        h.pass_round()
        self.assertEqual(h.state.phase, Phase.AUGMENT_CHOICE)
        self.assertEqual([c["id"] for c in h.view(0)["augment"]["candidates"]],
                         ["grass_ambush", "energy_reserve", "resource_recycle"])
        values = dict((a, h.registry.augments[a].ai_value) for a in ("grass_ambush", "energy_reserve", "resource_recycle"))
        self.assertEqual(max(values, key=values.get), "energy_reserve")
        action = AGENT.decide(context(h, 0))
        self.assertEqual((action.kind, action.route, action.choice_ids), (ActionKind.CHOOSE, "augment",
                                                                          ["energy_reserve"]))
        self.assertEqual(AGENT.decide(context(h, 1)).choice_ids, ["nimble_steps"])


if __name__ == "__main__":
    unittest.main()
