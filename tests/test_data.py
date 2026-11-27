"""T39（数据部分）：全部数据定义加载并通过校验。

技能/卡牌/强化/融合"都能执行"的部分在 M2/M3 的验收测试里覆盖（每个定义至少执行一次）。
本文件还覆盖：对非法数据的拒绝、数据清单（manifest）一致性。
"""

import json
import os
import shutil
import tempfile
import unittest

from nexus.core.data.registry import DataRegistry, default_data_dir
from nexus.core.data.ruleset import DataError
from nexus.core.enums import ActionKind, CardKind, ElementType, Role, SkillShape, StatusKind, Terrain

REQUIRED_SPECIES = (
    "pikachu raichu charmander charmeleon charizard squirtle wartortle blastoise "
    "bulbasaur ivysaur venusaur pidgey pidgeotto pidgeot snorlax gastly haunter gengar "
    "riolu lucario magikarp gyarados ralts kirlia gardevoir eevee flareon vaporeon jolteon "
    "onix steelix").split()


def _mutated(filename, mutate):
    """复制一份数据目录，改一个文件后返回新的 DataRegistry 构造调用（应抛 DataError）。"""
    tmp = tempfile.mkdtemp(prefix="pokenexus_data_")
    for name in os.listdir(str(default_data_dir())):
        if name.endswith(".json") and name != "manifest.json":
            shutil.copy(str(default_data_dir() / name), os.path.join(tmp, name))
    path = os.path.join(tmp, filename)
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    mutate(raw)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(raw, handle, ensure_ascii=False)
    return lambda: DataRegistry.load(type(default_data_dir())(tmp))


class TestDataLoads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = DataRegistry.load()

    def test_T39_counts(self):
        reg = self.reg
        self.assertEqual(len(reg.species), 31)
        self.assertEqual(len(reg.base_species_ids), 12)
        self.assertEqual(len(reg.skills), 42)
        self.assertEqual(len(reg.cards), 11)
        self.assertEqual(len(reg.augments), 18)
        self.assertEqual(len(reg.fusions), 6)
        self.assertEqual(sum(c.count for c in reg.cards.values()), 40)
        self.assertEqual(len(reg.terrain), 81)
        self.assertEqual(sorted(reg.species), sorted(REQUIRED_SPECIES))

    def test_T39_draft_pool_order_matches_rulebook(self):
        self.assertEqual(self.reg.base_species_ids, [
            "pikachu", "charmander", "squirtle", "bulbasaur", "pidgey", "snorlax",
            "gastly", "riolu", "magikarp", "ralts", "eevee", "onix"])

    def test_T39_ruleset_hash_is_stable_hex(self):
        other = DataRegistry.load()
        self.assertEqual(self.reg.ruleset_hash, other.ruleset_hash)
        self.assertEqual(len(self.reg.ruleset_hash), 64)
        int(self.reg.ruleset_hash, 16)

    def test_T39_augment_pools(self):
        tiers = self.reg.augment_ids_by_tier
        self.assertEqual(sorted(tiers), ["advanced", "final", "normal"])
        for tier, ids in tiers.items():
            self.assertEqual(len(ids), 6, tier)
        self.assertEqual(tiers["normal"][0], "sixth_sense")
        self.assertEqual(tiers["final"][-1], "final_resonance")

    def test_T39_every_skill_has_valid_shape_and_costs(self):
        for skill in self.reg.skills.values():
            self.assertIsInstance(skill.shape, SkillShape)
            self.assertGreaterEqual(skill.ap, 0)
            self.assertGreaterEqual(skill.ep, 0)
            self.assertTrue(len(skill.effects) >= 1)

    def test_T39_species_spot_values_from_rulebook(self):
        reg = self.reg
        cases = {
            "pikachu": (6, 2, 0, 3), "charmander": (7, 2, 0, 2), "squirtle": (9, 1, 1, 2),
            "bulbasaur": (8, 1, 1, 2), "pidgey": (6, 1, 0, 3), "snorlax": (12, 2, 1, 1),
            "gastly": (6, 2, 0, 2), "riolu": (7, 2, 0, 2), "magikarp": (5, 1, 0, 2),
            "ralts": (6, 1, 0, 2), "eevee": (7, 1, 0, 2), "onix": (10, 1, 2, 2),
        }
        for sid, (hp, atk, arm, mov) in sorted(cases.items()):
            st = reg.species[sid].stats
            self.assertEqual((st.hp, st.atk, st.arm, st.mov), (hp, atk, arm, mov), sid)
        self.assertEqual(reg.species["raichu"].stats.hp, 8)
        self.assertEqual(reg.species["blastoise"].stats.arm, 3)
        self.assertEqual(reg.species["jolteon"].stats.mov, 3)
        self.assertEqual(reg.species["gardevoir"].stats.atk, 3)

    def test_T39_movement_and_types(self):
        reg = self.reg
        self.assertEqual(reg.species["squirtle"].movement.name, "WATER_WALK")
        self.assertEqual(reg.species["pidgey"].movement.name, "FLY")
        self.assertEqual(reg.species["gastly"].movement.name, "PHASE")
        self.assertEqual(reg.species["pikachu"].role, Role.SPEED)
        self.assertEqual(reg.species["bulbasaur"].types, (ElementType.GRASS, ElementType.POISON))
        self.assertEqual(reg.species["charizard"].types, (ElementType.FIRE, ElementType.FLYING))
        self.assertEqual(reg.species["gyarados"].movement.name, "FLY")
        self.assertEqual(reg.species["lucario"].types, (ElementType.FIGHTING, ElementType.STEEL))
        self.assertEqual(reg.species["vaporeon"].movement.name, "WATER_WALK")
        self.assertEqual(reg.species["snorlax"].evolutions, ())

    def test_T39_skill_spot_values(self):
        reg = self.reg
        tb = reg.skills["thunderbolt"]
        self.assertEqual((tb.ap, tb.ep, tb.shape, tb.range, tb.damage_power, tb.element),
                         (3, 2, SkillShape.LINE, 4, 2, ElementType.ELECTRIC))
        self.assertTrue(tb.is_damage and not tb.is_delayed)
        qs = reg.skills["quick_attack"]
        self.assertEqual((qs.ap, qs.ep, qs.damage_power), (1, 1, -1))
        self.assertTrue(qs.no_counter)
        fs = reg.skills["future_sight"]
        self.assertEqual((fs.ap, fs.ep, fs.shape), (4, 3, SkillShape.GLOBAL))
        self.assertTrue(fs.is_delayed and fs.is_damage)
        self.assertFalse(reg.skills["protect"].is_damage)
        self.assertEqual(reg.skills["tackle"].ep, 0)
        self.assertEqual(reg.skills["splash"].ep, 0)

    def test_T39_cards(self):
        reg = self.reg
        counts = dict((cid, c.count) for cid, c in reg.cards.items())
        self.assertEqual(counts, {
            "potion": 8, "energy_drink": 5, "evolution_stone": 6, "eviolite": 4, "smoke_bomb": 4,
            "scanner": 4, "rain_dance": 2, "sunny_day": 2, "tm_protect": 2,
            "tm_energy_ball": 2, "tm_agility": 1})
        self.assertEqual(reg.cards["evolution_stone"].kind, CardKind.STONE)
        self.assertEqual(reg.cards["tm_agility"].teach, "agility")
        self.assertEqual(sorted(reg.map_items), [
            "energy_drink", "energy_drink", "eviolite", "evolution_stone",
            "potion", "potion", "scanner", "smoke_bomb"])

    def test_T39_type_chart(self):
        tc = self.reg.type_chart
        water = (ElementType.WATER,)
        self.assertEqual(tc.modifier(ElementType.ELECTRIC, water), 1)
        self.assertEqual(tc.modifier(ElementType.GRASS, (ElementType.WATER, ElementType.FLYING)), 0)   # +1 −1
        self.assertEqual(tc.modifier(ElementType.ROCK, (ElementType.FIRE, ElementType.FLYING)), 2)
        self.assertEqual(tc.modifier(ElementType.FIGHTING, (ElementType.FLYING, ElementType.POISON)), -2)
        self.assertEqual(tc.modifier(ElementType.ELECTRIC, (ElementType.WATER, ElementType.GROUND)), 0)
        self.assertEqual(tc.modifier(ElementType.POISON, (ElementType.STEEL,)), 0)
        # 草打 草/毒/飞 = −3，夹到下限 −2
        self.assertEqual(tc.modifier(ElementType.GRASS, (ElementType.GRASS, ElementType.POISON, ElementType.FLYING)), -2)

    def test_T39_map(self):
        reg = self.reg
        self.assertEqual(reg.terrain[0], Terrain.PLAIN)
        self.assertEqual(reg.terrain[2], Terrain.GRASS)       # C1
        self.assertEqual(reg.terrain[10], Terrain.HIGH)       # B2
        self.assertEqual(reg.terrain[36], Terrain.WATER)      # A5
        self.assertEqual(reg.terrain[37], Terrain.BRIDGE)     # B5
        self.assertEqual([i for i, t in enumerate(reg.terrain) if t == Terrain.RELIC], [38, 40, 42])
        self.assertEqual([i for i, t in enumerate(reg.terrain) if t == Terrain.CORE], [4, 76])
        self.assertEqual([i for i, t in enumerate(reg.terrain) if t == Terrain.WATER],
                         [30, 32, 36, 39, 41, 44, 48, 50])

    def test_T39_ruleset_values(self):
        rs = self.reg.ruleset
        self.assertEqual([rs.ap_of(n) for n in range(1, 13)], [6, 6, 6, 7, 7, 7, 7, 8, 8, 8, 8, 8])
        self.assertEqual(rs.draft_order, (0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0))
        self.assertEqual(rs.cost(ActionKind.BASIC_ATTACK), 2)
        self.assertEqual(rs.cost(ActionKind.MOVE_EXPLORE), 2)
        self.assertEqual(rs.status_duration(StatusKind.POISON), 3)
        self.assertEqual(rs.status_duration(StatusKind.BIND), 1)
        self.assertEqual((rs.ep_initial, rs.ep_max, rs.ep_recovery), (2, 3, 1))
        self.assertEqual((rs.hand_limit, rs.hand_initial, rs.max_rounds), (6, 3, 12))
        self.assertEqual(rs.field_duration_for("smoke"), "round_end")
        self.assertEqual(rs.field_duration_for("wet"), 2)

    def test_T39_fusion_requirements(self):
        reg = self.reg
        tags = lambda sid: reg.species[sid].tags()  # noqa: E731
        self.assertTrue(reg.fusions["conductive_network"].satisfied_by(tags("pikachu"), tags("squirtle")))
        self.assertTrue(reg.fusions["conductive_network"].satisfied_by(tags("squirtle"), tags("pikachu")))
        self.assertFalse(reg.fusions["conductive_network"].satisfied_by(tags("pikachu"), tags("raichu")))
        self.assertTrue(reg.fusions["fire_wing"].satisfied_by(tags("charizard"), tags("charmander")))
        self.assertTrue(reg.fusions["offense_defense"].satisfied_by(tags("riolu"), tags("snorlax")))
        self.assertTrue(reg.fusions["mind_network"].satisfied_by(tags("ralts"), tags("gastly")))
        self.assertTrue(reg.fusions["grow_together"].satisfied_by(tags("magikarp"), tags("onix")))


class TestDataRejection(unittest.TestCase):
    def assertRejected(self, filename, mutate, fragment=None):
        try:
            _mutated(filename, mutate)()
        except DataError as exc:
            if fragment:
                self.assertIn(fragment, str(exc))
            return
        self.fail("非法数据未被拒绝：%s" % filename)

    def test_duplicate_species_id(self):
        self.assertRejected("species.json", lambda raw: raw["species"].append(dict(raw["species"][0])))

    def test_unknown_skill_reference(self):
        self.assertRejected("species.json", lambda raw: raw["species"][0].update(skills=["no_such_skill"]))

    def test_negative_stat(self):
        self.assertRejected("species.json", lambda raw: raw["species"][0]["stats"].update(atk=-1))

    def test_evolution_stage_mismatch(self):
        self.assertRejected("species.json", lambda raw: raw["species"][13].update(stage=2))  # raichu

    def test_evolution_stats_not_accumulated(self):
        self.assertRejected("species.json", lambda raw: raw["species"][13]["stats"].update(atk=9))

    def test_orphan_evolved_form(self):
        self.assertRejected("species.json", lambda raw: raw["species"][0].update(evolutions=[]))

    def test_wrong_base_count(self):
        self.assertRejected("species.json", lambda raw: raw["species"][5].update(base=False))  # snorlax

    def test_wrong_deck_total(self):
        self.assertRejected("cards.json", lambda raw: raw["cards"][0].update(count=7))

    def test_wrong_map_items(self):
        self.assertRejected("cards.json", lambda raw: raw.update(map_items=["potion"] * 8))

    def test_unknown_effect_op(self):
        self.assertRejected("skills.json", lambda raw: raw["skills"][0]["effects"].append({"op": "teleport"}))

    def test_skill_element_not_in_chart(self):
        self.assertRejected("skills.json", lambda raw: raw["skills"][0].update(element="dark"))

    def test_line_skill_without_unknown(self):
        self.assertRejected("skills.json", lambda raw: raw["skills"][0]["target"].update(allow_unknown=False))

    def test_map_size(self):
        self.assertRejected("map_standard.json", lambda raw: raw["rows"].pop())

    def test_map_unknown_symbol(self):
        self.assertRejected("map_standard.json", lambda raw: raw["rows"].__setitem__(0, "Z" + raw["rows"][0][1:]))

    def test_missing_ruleset_key(self):
        self.assertRejected("ruleset.json", lambda raw: raw.pop("event_cap"))

    def test_negative_ruleset_value(self):
        self.assertRejected("ruleset.json", lambda raw: raw["ep"].update(max=-1))

    def test_small_augment_pool(self):
        # 普通池从 6 个删到 2 个，低于候选数 3
        self.assertRejected("augments.json", lambda raw: [raw["augments"].pop(0) for _ in range(4)])

    def test_augment_pool_still_large_enough(self):
        # 删 1 个剩 5 个，仍然合法：校验器不应误报
        _mutated("augments.json", lambda raw: raw["augments"].pop(0))()

    def test_missing_file(self):
        tmp = tempfile.mkdtemp(prefix="pokenexus_data_")
        with self.assertRaises(DataError):
            DataRegistry.load(type(default_data_dir())(tmp))


class TestDataManifest(unittest.TestCase):
    def test_manifest_matches_data(self):
        reg = DataRegistry.load()
        path = default_data_dir() / "manifest.json"
        self.assertTrue(path.exists(), "manifest.json 不存在：请运行 python tools/validate_data.py --write-manifest")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["ruleset_hash"], reg.ruleset_hash,
                         "数据已变化但 manifest 未更新：确认改动已记入 CHANGELOG 后运行 "
                         "python tools/validate_data.py --write-manifest")


if __name__ == "__main__":
    unittest.main()
