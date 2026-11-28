"""T39（执行部分）：42 个技能每个都经由引擎真实执行一次，核对规则书写的数值与效果。

摆位：施法者伊布（ATK 1、ARM 0）在 E3；相邻敌人"近"在 E2；距离 2 的敌人"远"在 G3；友军在 E4。
四只都是一般属性——只有格斗 +1、幽灵免疫，其余中性——所以期望值都可以手算：
    伤害 = 1 + 威力 + 属性修正（免疫为 0，最低 1）
每个用例还确认：该命令确实出现在合法命令里（候选生成没有漏掉某种形状）、
结算后的状态存档再读回哈希不变、事件的攻击属性与技能一致。
"""

import unittest
from types import SimpleNamespace

from nexus.core.constants import tile_id
from nexus.core.engine.serialization import state_from_dict, state_hash, state_to_dict
from nexus.core.enums import ActionKind, ContentKind, FieldKind, StatusKind
from nexus.core.model_units import StatusInstance
from tests.helpers import duel, registry

E2, D2, D3, E3, F3, G3, H3 = (tile_id(4, 1), tile_id(3, 1), tile_id(3, 2), tile_id(4, 2),
                               tile_id(5, 2), tile_id(6, 2), tile_id(7, 2))
E4 = tile_id(4, 3)
FULL = 7                                   # 伊布的 HP

# (技能, 目标, 执行后"近"的 HP, 执行后"远"的 HP, "远"的位置, 其它断言)
CASES = [
    ("thunder_shock", "far", FULL, 5, G3, {"far_status": "electrified"}),
    ("quick_attack", "near", 6, FULL, G3, {"caster_hp": FULL}),            # 不触发反击
    ("ember", "far", FULL, 5, G3, {"far_status": "burn"}),
    ("smokescreen", "self", FULL, FULL, G3, {"caster_field": "smoke"}),
    ("water_gun", "far", FULL, 5, G3, {"wet": [F3, G3]}),
    ("withdraw", "self", FULL, FULL, G3, {"caster_shield": 2}),
    ("vine_whip", "far", FULL, 5, G3, {"far_status": "bind"}),
    ("leech_seed", "far", FULL, FULL, G3, {"far_status": "leech", "caster_hp": FULL}),   # 非伤害技能：无反击
    ("gust", "far", FULL, 5, H3, {}),
    ("search", "scout", FULL, FULL, G3, {"scouted": [D3, F3]}),            # 最多 2 格各侦察一级
    ("slam", "self", 5, FULL, G3, {"near_status": "weaken", "caster_hp": 6}),
    ("rest", "self", FULL, FULL, G3, {"caster_hp_before": 4, "caster_status": "sleep"}),
    ("lick", "near", FULL, FULL, G3, {"caster_hp": 6}),                    # 幽灵对一般：免疫（0）
    ("conceal", "self", FULL, FULL, G3, {"caster_field": "smoke"}),
    ("aura_sphere", "far", FULL, 4, G3, {}),                               # 格斗对一般 +1
    ("detect", "self", FULL, FULL, G3, {"caster_status": "protect"}),
    ("tackle", "near", 6, FULL, G3, {"caster_hp": 6}),
    ("splash", "self", FULL, FULL, G3, {"caster_bonus": 1}),
    ("confusion", "far", FULL, 5, G3, {}),
    ("heal_pulse", "ally", FULL, FULL, G3, {"ally_hp_before": 4, "ally_hp": FULL}),
    ("help", "ally", FULL, FULL, G3, {"ally_ep_before": 2, "ally_ep": 3}),
    ("rock_slide", "far", FULL, 5, G3, {}),
    ("bind", "near", 6, FULL, G3, {"near_status": "bind", "caster_hp": 6}),
    ("protect", "self", FULL, FULL, G3, {"caster_status": "protect"}),
    ("energy_ball", "far", FULL, 5, G3, {}),
    ("agility", "self", FULL, FULL, G3, {"caster_bonus": 2}),
    ("thunderbolt", "far", FULL, 4, G3, {"far_status": "electrified"}),
    ("flamethrower", "far", FULL, 4, G3, {"far_status": "burn", "far_field": "fire"}),   # 末端火焰
    ("heat_wave", "self", 5, 5, G3, {"near_status": "burn", "far_status": "burn", "caster_hp": 6}),
    ("water_pulse", "far", FULL, 5, H3, {"wet": [F3, G3]}),
    ("hydro_pump", "far", FULL, 4, G3, {"wet": [F3, G3]}),
    ("synthesis", "self", FULL, FULL, G3, {"caster_hp_before": 3}),
    ("leaf_storm", "self", 5, 5, G3, {"near_status": "bind", "far_status": "bind", "caster_hp": 6}),
    ("wing_attack", "near", 4, FULL, G3, {"caster_hp": 6}),
    ("air_slash", "far", FULL, 4, H3, {}),
    ("shadow_ball", "far", FULL, FULL, G3, {}),                            # 幽灵对一般：免疫
    ("hex", "far", FULL, FULL, G3, {}),                                    # 幽灵对一般：免疫（见下面的单独用例）
    ("close_combat", "near", 2, FULL, G3, {"caster_status": "weaken", "caster_hp": 6}),
    ("crunch", "near", 4, FULL, G3, {"caster_hp": 6}),
    ("psychic", "far", FULL, 4, H3, {}),
    ("future_sight", "global", FULL, FULL, G3, {"delayed": 1}),
    ("iron_tail", "near", 3, FULL, G3, {"caster_hp": 6}),
]

TARGET_TILE = {"near": E2, "far": G3, "ally": E4}


def _field(h, tile, name):
    return h.state.tiles[tile].field == FieldKind[name.upper()]


def _has(unit, name):
    return unit.has_status(StatusKind[name.upper()])


CHECKS = {
    "near_status": lambda h, u, v: _has(u.near, v),
    "far_status": lambda h, u, v: _has(u.far, v),
    "caster_status": lambda h, u, v: _has(u.caster, v),
    "caster_hp": lambda h, u, v: u.caster.hp == v,
    "caster_shield": lambda h, u, v: u.caster.shield == v,
    "caster_bonus": lambda h, u, v: u.caster.movement_bonus == v,
    "caster_field": lambda h, u, v: _field(h, E3, v),
    "far_field": lambda h, u, v: _field(h, G3, v),
    "wet": lambda h, u, v: [_field(h, t, "wet") for t in v] == [True] * len(v),
    "delayed": lambda h, u, v: len(h.state.delayed) == v,
    "scouted": lambda h, u, v: [h.view(0)["tiles"][t]["intel"]["level"] for t in v] == ["L1"] * len(v),
    "ally_hp": lambda h, u, v: u.ally.hp == v,
    "ally_ep": lambda h, u, v: u.ally.ep == v,
}


class TestT39EverySkillExecutes(unittest.TestCase):
    def test_every_skill_runs_through_the_engine_with_its_documented_effect(self):
        self.assertEqual(sorted(case[0] for case in CASES), sorted(registry().skills))   # 42 个一个不少
        for skill_id, kind, near_hp, far_hp, far_pos, extra in CASES:
            with self.subTest(skill=skill_id):
                self._run(skill_id, kind, near_hp, far_hp, far_pos, extra)

    def _run(self, skill_id, kind, near_hp, far_hp, far_pos, extra):
        h, caster, far = duel("eevee", "eevee", E3, G3, ep=3)
        near = h.set_active(h.morph(h.dormant_of(1).id, "eevee").id, E2, ep=3)
        ally = h.set_active(h.morph(h.dormant_of(0).id, "eevee").id, E4,
                            hp=extra.get("ally_hp_before"), ep=extra.get("ally_ep_before", 3))
        h.refresh_vision()                              # 让施法者看得见相邻与距离 2 的敌人
        h.learn(caster.id, skill_id)
        caster.hp = extra.get("caster_hp_before", FULL)
        kwargs = {"target_tile": TARGET_TILE.get(kind)}
        if kind == "global":
            kwargs["target_unit"] = h.state.players[0].token_by_unit[far.id]
        if kind == "scout":
            for tile in (D3, F3):
                h.set_content(tile, ContentKind.EMPTY)
            kwargs["payload"] = {"scout_tiles": [D3, F3]}
        action = h.action(0, ActionKind.SKILL, unit_id=caster.id, skill_id=skill_id, **kwargs)

        if kind != "scout":                             # 搜索的候选是单格，其余形状必须枚举得出这条命令
            offered = [a.to_dict() for a in h.legal(0)]
            self.assertTrue(action.to_dict() in offered, "%s 不在合法命令里" % skill_id)
        result = h.engine.apply(action)

        self.assertTrue(result.accepted, (skill_id, result.error_code))
        self.assertEqual((near.hp, far.hp, far.position), (near_hp, far_hp, far_pos), skill_id)
        units = SimpleNamespace(caster=caster, near=near, far=far, ally=ally)
        for key, value in extra.items():
            if key in CHECKS:
                self.assertTrue(CHECKS[key](h, units, value), "%s: %s" % (skill_id, key))
        element = h.registry.skills[skill_id].element
        for event in h.engine.last_events:
            if event.kind in ("attack_launched", "damage") and not event.is_reaction:
                self.assertEqual(event.data["element"], None if element is None else element.name.lower(),
                                 "%s：事件的攻击属性" % skill_id)
        restored = state_from_dict(state_to_dict(h.state))
        self.assertEqual(state_hash(restored), state_hash(h.state), skill_id)

    def test_hex_deals_extra_2_against_a_statused_target(self):
        for statused, expected in ((False, 4), (True, 2)):
            with self.subTest(statused=statused):
                h, caster, far = duel("eevee", "pikachu", E3, G3, ep=3)   # 皮卡丘不免疫幽灵
                h.learn(caster.id, "hex")
                if statused:
                    far.statuses.append(StatusInstance(kind=StatusKind.BURN, source_unit_id=None, remaining=1))

                h.act(h.action(0, ActionKind.SKILL, unit_id=caster.id, skill_id="hex", target_tile=G3))

                self.assertEqual(far.hp, expected)      # 1 + 1；目标有异常时再 +2

    def test_search_rejects_more_than_two_tiles_or_the_same_tile_twice(self):
        h, caster, far = duel("eevee", "eevee", E3, G3, ep=3)
        h.learn(caster.id, "search")
        for tile in (D3, F3, D2):
            h.set_content(tile, ContentKind.EMPTY)
        three = h.action(0, ActionKind.SKILL, unit_id=caster.id, skill_id="search",
                         payload={"scout_tiles": [D3, F3, D2]})
        self.assertEqual(h.try_act(three).error_code, "ILLEGAL_TARGET")
        twice = h.action(0, ActionKind.SKILL, unit_id=caster.id, skill_id="search", payload={"scout_tiles": [D3, D3]})
        self.assertEqual(h.try_act(twice).error_code, "ILLEGAL_TARGET")
