"""M4 界面模型（不依赖 Qt）：棋盘模型、选目标逻辑、界面用词，以及"这几个模块真的不导入 Qt"。

用的都是真实对局里走到一半的投影：界面画出来的东西必须与投影里有的东西一一对应——不多画（看不到的敌人、
不知道的暗格内容），也不少画（自己看得见的每一个单位）。
"""

import copy
import json
import subprocess
import sys
import unittest
from typing import Any, Dict, List, Tuple

from nexus.ai.rule_agent import RuleAgent
from nexus.app.match_controller import ControllerState as S, MatchController
from nexus.core.actions import CommandOption
from nexus.core.data.ruleset import Ruleset
from nexus.core.engine.spectator import build_spectator_view
from nexus.core.constants import tile_name
from nexus.core.enums import ActionKind, StatusKind, VictoryRoute
from nexus.presentation import handbook_text, view_model as vm
from nexus.presentation import result_text, targeting
from tests.acceptance.test_m4_app import ROOT, SCRIPT, play, turn
from tests.helpers import CuriousAgent, registry

QT_FREE = ("nexus.presentation.view_model", "nexus.presentation.settings", "nexus.presentation.targeting",
           "nexus.presentation.battle_text", "nexus.presentation.result_text", "nexus.presentation.handbook_text")
State = Tuple[MatchController, Dict[str, Any], List[CommandOption]]


def decisions(seed: int, script=SCRIPT, factory=RuleAgent, stop=None) -> State:
    """逐个产出真实对局里的每个决策点：(控制器, 决策者当时的投影, 他当时的合法命令)。
    ``stop(controller)`` 成立的那个决策点产出之后就停。"""
    controller = MatchController(registry(), factory)
    controller.new_game(seed, ai_players=(0, 1))
    for _step in range(20000):
        if controller.state == S.FINISHED:
            return
        if controller.state in (S.ACTING, S.AI_TURN):
            player = controller.engine.state.active_player
            yield controller, controller.engine.view_for(player), controller.engine.command_options(player)
            if stop is not None and stop(controller):
                return
        turn(controller, script)


def first_state(seed: int, predicate, **kwargs) -> State:
    """这一局里第一个满足 ``predicate(view)`` 的决策点。"""
    for state in decisions(seed, **kwargs):
        if predicate(state[1]):
            return state
    raise AssertionError("这一局里没有出现要找的局面")


class TestQtFree(unittest.TestCase):
    def test_the_model_modules_do_not_even_import_qt(self):
        """换一套界面（规格书原本写的是 Unity）时，这些模块要能原样拿走。"""
        code = "import sys\nfor name in %r:\n    __import__(name)\nprint([m for m in sys.modules if m.startswith('PyQt5')])" % (QT_FREE,)
        output = subprocess.check_output([sys.executable, "-X", "utf8", "-c", code], cwd=str(ROOT)).decode("utf-8")
        self.assertEqual(output.strip().splitlines()[-1], "[]")


class TestBoardModel(unittest.TestCase):
    def test_a_players_board_shows_exactly_what_their_own_view_contains(self):
        def mixed(view):
            """既看得见一些敌人，又有"最后出现过的位置知道、现在看不见"的敌人。"""
            records = view["enemy_units"]
            seen = [r for r in records if r["visible"] and not r["defeated"]]
            return bool(seen and vm.build_board(view).ghosts)

        view = first_state(5, mixed)[1]
        viewer = int(view["meta"]["viewer"])
        model = vm.build_board(view)
        self.assertEqual([tile.id for tile in model.tiles], list(range(81)))
        own = set(int(u["id"]) for u in view["own_units"] if u["position"] is not None)
        self.assertEqual(set(u.unit_id for u in model.units if u.owner == viewer), own)       # 自己的单位一个不少
        records = dict((r["token"], r) for r in view["enemy_units"])
        for unit in model.units:
            if unit.owner == viewer:
                continue
            record = records[unit.token]
            self.assertEqual((unit.known, unit.unit_id, unit.name), (
                bool(record["species_known"]), record["unit_id"] if record["species_known"] else None,
                record["name"] if record["species_known"] else "未知"))                        # 身份没揭示就只画剪影
            info = view["tiles"][unit.position]
            self.assertTrue(info["occupant"] == unit.token or (info.get("intel") or {}).get("unit_token") == unit.token)
        for info in view["tiles"]:
            tile = model.tiles[info["id"]]
            self.assertEqual(tile.dark, not info["cleared"] and tile.unit is None)
            if not info["cleared"] and tile.unit is None and not info.get("intel"):
                self.assertEqual((tile.glyph, tile.text), ("?", "未知：只知道地形"))
            elif info["cleared"] or tile.unit is not None:
                self.assertEqual(tile.glyph, "")
        self.assertTrue(model.ghosts)                                                            # 最后已知位置画成虚影
        for token, tile, name in model.ghosts:
            record = records[token]
            self.assertEqual((tile, name), (record["last_position"], record["name"] if record["species_known"] else "未知"))
            self.assertFalse(record["visible"] or record["defeated"])
            self.assertIsNone(model.unit_at(tile))                                              # 那一格上没有画着别的单位
        expected = [r["token"] for r in view["enemy_units"] if not r["visible"] and not r["defeated"]
                    and r["last_position"] is not None and model.unit_at(r["last_position"]) is None]
        self.assertEqual(sorted(token for token, _tile, _name in model.ghosts), sorted(expected))

    def test_the_spectator_board_shows_everything_where_it_really_is(self):
        spec = play(5).spectator_view()
        model = vm.build_spectator_board(spec, registry())
        alive = [u for u in spec["units"] if u["position"] is not None]
        self.assertEqual(len(model.tiles), 81)
        self.assertEqual(sorted(u.unit_id for u in model.units), sorted(int(u["id"]) for u in alive))
        for data in alive:
            unit = model.unit_at(int(data["position"]))
            self.assertEqual((unit.owner, unit.name, unit.dormant), (
                int(data["owner"]), data["name"], data["life"] == "DORMANT"))
        shown = 0
        for info in spec["tiles"]:
            tile = model.tiles[info["id"]]
            if info["content"] and tile.unit is None:
                self.assertTrue(tile.dark and tile.glyph, info)                                 # 暗格里的真实内容有标记
                shown += 1
            elif tile.unit is None:
                self.assertFalse(tile.dark)
        self.assertGreater(shown, 0)

    def test_the_debug_overlay_lists_hidden_content_and_unseen_units(self):
        """全图调试（开发菜单）：在玩家视角的板面上另外标出暗格里的真实内容和这个观看者还不知道的单位。"""
        controller, view, _options = first_state(5, lambda v: bool(v["enemy_units"]))
        model = vm.build_board(view)
        spec = build_spectator_view(controller.engine.state, registry())
        labels, hidden = vm.debug_overlay(spec, model)
        self.assertTrue(labels)
        for tile, text in labels.items():
            self.assertTrue(spec["tiles"][tile]["content"])                       # 只标真有内容的格
            self.assertTrue(text.startswith("隐·"))
        self.assertTrue(hidden)
        for tile, name, owner in hidden:
            unit = next(u for u in spec["units"] if int(u["position"]) == tile and u["name"] == name)
            self.assertEqual((int(unit["owner"]), unit["life"] == "DEFEATED"), (owner, False))   # 没画出来的活单位
            self.assertIsNone(model.unit_at(tile))
        unseen = [u for u in spec["units"] if u["position"] is not None and u["life"] != "DEFEATED"
                  and model.unit_at(int(u["position"])) is None]
        self.assertEqual(len(hidden), len(unseen))


class TestVocabulary(unittest.TestCase):
    def test_every_type_role_action_and_route_has_a_name_on_screen(self):
        rules = registry()
        types = set(t.name.lower() for species in rules.species.values() for t in species.types)
        self.assertTrue(types <= set(vm.TYPE_NAMES), types - set(vm.TYPE_NAMES))
        roles = set(species.role.name.lower() for species in rules.species.values())
        self.assertTrue(roles <= set(vm.ROLE_NAMES), roles - set(vm.ROLE_NAMES))
        self.assertEqual(set(vm.ACTION_NAMES), set(ActionKind))
        self.assertEqual(set(vm.ROUTE_NAMES), set(route.name.lower() for route in VictoryRoute))
        self.assertEqual(set(result_text.ROUTE_TEXT), set(vm.ROUTE_NAMES))

    def test_type_text_names_every_type_and_passes_unknown_ones_through(self):
        self.assertEqual(vm.type_text(["fire", "flying"]), "火／飞行")
        self.assertEqual(vm.type_text([]), "")
        self.assertEqual(vm.type_text(["cosmic"]), "cosmic")


class TestTargeting(unittest.TestCase):
    def test_every_board_command_is_reached_by_clicking_the_tile_it_lands_on(self):
        """一整局里，每一条要落在棋盘某一格上的合法命令，都在那一格对应的命令里；悬停预览的是路径最短的那条。"""
        checked = several = untargeted = 0
        for _controller, view, options in decisions(5):
            for option in options:
                kind = option.action.kind
                if kind not in targeting.BOARD_KINDS:
                    continue
                state = targeting.start_targeting(options, kind, option.action.unit_id, option.action.skill_id)
                tile = targeting.target_tile(option)
                if tile is None:
                    # 自身 / 周围的技能不用点格：界面直接把这一类命令的第一条拿去确认，所以这一类只能有一条
                    self.assertEqual(len(targeting.group_of(options, kind, option.action.unit_id, option.action.skill_id)), 1)
                    self.assertEqual(state.tiles, {})
                    untargeted += 1
                    continue
                choices = state.choices_at(tile)
                self.assertIn(id(option), [id(o) for o in choices])
                self.assertLessEqual(len(state.option_at(tile).action.path), len(option.action.path))
                self.assertEqual(state.highlights()[tile], targeting.HIGHLIGHT[kind])
                if kind != ActionKind.SKILL:
                    self.assertIn(tile, targeting.footprint(option, view))
                checked += 1
                several += len(choices) > 1
        self.assertGreater(checked, 100)
        self.assertGreater(several, 0)                    # 同一格有几条命令（从不同位置探索它）的情况真的出现过
        self.assertGreater(untargeted, 0)

    def test_momentum_and_rift_choices(self):
        momentum = first_state(3, lambda v: (v["pending"] or {}).get("kind") == "momentum_move")[1:]
        view, options = momentum
        tiles, skip = targeting.momentum_tiles(options), targeting.momentum_skip(options)
        self.assertTrue(tiles and skip is not None)
        self.assertEqual(sorted(tiles), sorted(int(t) for t in view["pending"]["context"]["options"]))
        choose = [o for o in options if o.action.kind == ActionKind.CHOOSE]
        self.assertEqual(sorted(id(o) for o in choose), sorted(id(o) for o in list(tiles.values()) + [skip]))
        rift = self._rift()
        view, options = rift
        self.assertEqual(targeting.momentum_tiles(options), {})                 # 战斗惯性的那套不适用于裂隙
        skips = [o for o in options if o.action.kind == ActionKind.CHOOSE and list(o.action.choice_ids) == ["skip"]]
        self.assertEqual(len(skips), 1)                                          # 裂隙可以放弃
        offered = set(o.action.choice_ids[0] for o in options if o.action.kind == ActionKind.CHOOSE)
        self.assertEqual(offered, set(["skip"] + list(view["pending"]["context"]["candidates"])))

    @staticmethod
    def _rift():
        for seed in range(1, 41):
            try:
                return first_state(seed, lambda v: v["pending"] is not None and v["pending"]["kind"] != "momentum_move")[1:]
            except AssertionError:
                continue
        raise AssertionError("40 局里没有遇到裂隙的待选择")


class TestHandbookText(unittest.TestCase):
    """情报手册（规格书 §13）：随对局变化的只有"你的情报"一行，其余是公开的规则说明，数值取自规则集。"""

    @classmethod
    def setUpClass(cls):
        cls.rules = registry().ruleset
        cls.sections = handbook_text.reference_sections(cls.rules)
        cls.text = "\n".join(line for _title, lines in cls.sections for line in lines)
        cls.text += "\n" + "\n".join(handbook_text.board_rules_lines(cls.rules))

    def test_the_summary_counts_the_same_tiles_the_board_draws_dark(self):
        """三整局里的每一个决策点：手册说"还暗着的格"数 = 棋盘上画成暗格的数；四类加起来正好是整张棋盘。"""
        seen = {"clue": 0, "identified": 0}
        checked = 0
        for seed, script, factory in ((5, SCRIPT, RuleAgent), (24, CuriousAgent(), CuriousAgent),
                                      (15, CuriousAgent(), CuriousAgent)):
            for _controller, view, _options in decisions(seed, script=script, factory=factory):
                counts = handbook_text.intel_counts(view)
                dark = sum(1 for tile in vm.build_board(view).tiles if tile.dark)
                self.assertEqual(dark, counts["unknown"] + counts["clue"] + counts["identified"])
                self.assertEqual(sum(counts.values()), 81)
                self.assertEqual(handbook_text.intel_summary(view),
                                 "你的情报（只有你自己知道）：还暗着的格 %d——未知 %d · 只有线索 %d · 已识别 %d；"
                                 "其余 %d 格已经打开（已清理，或上面有单位）" % (
                                     dark, counts["unknown"], counts["clue"], counts["identified"], counts["open"]))
                for key in seen:
                    seen[key] = max(seen[key], counts[key])
                checked += 1
        self.assertGreater(checked, 400)
        self.assertTrue(all(seen.values()), seen)                    # 有线索的格、已识别的格都真的出现过

    def test_the_reference_text_takes_its_numbers_from_the_ruleset(self):
        rules, victory, vp = self.rules, self.rules.victory, self.rules.vp
        for expected in (
                "每个玩家独立获得情报", "L0 未知：仅地形", "L1 感知：", "L2 识别：", "L3 揭示：", "线索不是唯一对应",
                "曼哈顿 %d 格" % rules.vision_range,
                "宣言是 %d AP" % rules.cost(ActionKind.DECLARE),
                "第 %d–%d 轮可以宣言" % (rules.declare_min_round, rules.declare_max_round),
                "RP≥%d、至少 %d 类贡献" % (victory["ace"]["rp"], victory["ace"]["kinds"]),
                "至少 %d 只激活存活单位 RP≥%d、激活存活单位总 RP≥%d" % (
                    victory["resonance"]["count"], victory["resonance"]["unit_rp"], victory["resonance"]["total_rp"]),
                "CP≥%d，同时稳定控制至少 %d 座遗迹" % (victory["hegemony"]["cp"], victory["hegemony"]["relics"]),
                "击倒对方至少 %d 只单位" % victory["suppression"]["kills"], "对方全部 %d 只单位" % rules.team_size,
                "第 %d 轮结束仍无胜者" % rules.max_rounds, "每击倒敌人 %d 分" % vp["ko"],
                "任一存活激活单位 RP≥%d 额外 %d 分" % (victory["ace"]["rp"], vp["ace_bonus"]),
                "前 %d 次主动行动按基础费用，之后每次 +%d AP" % (rules.fatigue_free, rules.fatigue_extra),
                "初始 %d、上限 %d，每轮开始恢复 %d" % (rules.ep_initial, rules.ep_max, rules.ep_recovery)):
            self.assertIn(expected, self.text)
        self.assertEqual([title for title, _lines in self.sections], ["情报等级", "胜利条件", "行动经济", "异常状态"])
        # 异常、地形、场地（规则书 §2、§5.2、§7.2 的数值）
        for expected in (
                "灼烧（%d 次轮末）：轮末固定 %d 点伤害" % (rules.status_duration(StatusKind.BURN), rules.status_tick_damage),
                "中毒（%d 次轮末）" % rules.status_duration(StatusKind.POISON),
                "守住（%d 次轮末）：抵消下一次直接攻击的伤害" % rules.status_duration(StatusKind.PROTECT),
                "冰冻、睡眠解除之后", "护盾上限 %d" % rules.shield_cap,
                "遗迹（%s）" % "、".join(tile_name(int(t)) for t in rules.relic_tiles),
                "%s 属于蓝方，%s 属于红方" % tuple(tile_name(int(t)) for t in rules.core_tiles),
                "火焰——进入或轮末固定 %d 点伤害" % rules.fire_field_damage,
                "传导固定 %d 点伤害" % rules.conduction_damage, "草场——轮末回复 %d HP" % rules.grass_field_heal,
                "局部场地默认持续 %d 次轮末" % rules.field_duration, "烟雾弹的烟雾只到本轮末"):
            self.assertIn(expected, self.text)
        self.assertEqual(len(handbook_text.status_lines(rules)), len(StatusKind) + 2)
        # 规则书 §3 原文的数值：第 1–3 轮 6 AP、第 4–7 轮 7 AP、第 8–12 轮 8 AP
        self.assertIn("第 1–3 轮每轮 6 AP，第 4–7 轮每轮 7 AP，第 8–12 轮每轮 8 AP；AP 不跨轮保存。", self.text)

    def test_changing_the_rule_data_changes_the_text(self):
        """手册里的数字不是写死的：改了规则集，文字跟着变。"""
        raw = copy.deepcopy(json.loads((ROOT / "nexus" / "core" / "data" / "json" / "ruleset.json").read_text(
            encoding="utf-8")))
        raw["victory"]["ace"]["rp"] = 9
        raw["victory"]["hegemony"]["relics"] = 3
        raw["max_rounds"], raw["ap_schedule"] = 10, [{"from_round": 1, "ap": 5}]
        raw["status"]["burn"], raw["fire_field_damage"] = 5, 2
        moved = Ruleset(raw)
        text = "\n".join(line for _title, lines in handbook_text.reference_sections(moved) for line in lines)
        text += "\n" + "\n".join(handbook_text.board_rules_lines(moved))
        for changed in ("一只存活单位 RP≥9", "任一存活激活单位 RP≥9", "至少控制 3 座遗迹", "始终至少控制 3 座遗迹",
                        "第 1–10 轮每轮 5 AP", "第 10 轮结束仍无胜者", "灼烧（5 次轮末）", "固定 2 点伤害"):
            self.assertIn(changed, text)
        self.assertNotIn("RP≥8", text)


if __name__ == "__main__":
    unittest.main()
