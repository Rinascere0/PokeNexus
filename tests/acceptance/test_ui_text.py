"""M4 界面文字与设置（不依赖 Qt）：确认气泡与选择框里的文字、结算屏的几句话和几张表、界面设置的读写。

气泡里的"风险提示"只能说规则书里公开的可能性，不能透露那一格里实际藏着什么——这里用真值来对账。
"""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nexus.ai.rule_agent import RuleAgent
from nexus.app import save_service
from nexus.core.actions import ActionKind
from nexus.core.constants import tile_name
from nexus.core.data.ruleset import Ruleset
from nexus.presentation import battle_text, result_text, view_model as vm
from nexus.presentation import settings as settings_module
from nexus.presentation.settings import DEFAULTS, Settings
from tests.acceptance.test_m4_app import ROOT, SCRIPT, play
from tests.acceptance.test_ui_model import decisions, first_state
from tests.helpers import CuriousAgent, registry

TILE = re.compile(r"\b[A-I][1-9]\b")
RISKY = (ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE, ActionKind.SCOUT)
WORD = re.compile(r"[A-Za-z][A-Za-z_]{2,}")        # 三个字母以上的英文词：面板缩写与按键名之外不该出现
ALLOWED = frozenset(("ATK", "ARM", "MOV", "Esc", "Enter"))


def without_tile_names(text: str) -> str:
    return TILE.sub("□", text)


def after_round(number: int):
    return lambda controller: controller.engine.state.round > number


class TestBattleText(unittest.TestCase):
    def test_every_legal_command_of_three_whole_games_can_be_written_out(self):
        """每一条合法命令都写得成确认气泡与选择框里的一行，并且带着引擎算出的费用
        （结束轮次的气泡写的是"还剩多少 AP"，战斗惯性的免费移动不带费用）。"""
        kinds = set()
        for seed, script, factory in ((5, SCRIPT, RuleAgent), (24, CuriousAgent(), CuriousAgent),
                                      (15, CuriousAgent(), CuriousAgent)):
            for _controller, view, options in decisions(seed, script=script, factory=factory):
                for option in options:
                    kind = option.action.kind
                    bubble, line = battle_text.describe(option, view), battle_text.pick_line(option, view)
                    self.assertTrue(bubble.strip() and line.strip(), (kind, bubble, line))
                    self.assertIn(vm.cost_text(option), line)
                    if kind not in (ActionKind.CHOOSE, ActionKind.END):
                        self.assertIn(vm.cost_text(option), bubble)
                    self.assertTrue(battle_text.choice_title(kind).strip())
                    kinds.add(kind.name)
        self.assertEqual(kinds, set(kind.name for kind in ActionKind))

    def test_the_bubble_never_says_what_is_inside_an_unexplored_tile(self):
        """同一个单位、同一种费用，去探索 / 侦察两格内容不同的暗格：气泡里除了格名必须一字不差。"""
        groups = {}  # (行动类型, 单位的名字, 费用, 现在还剩的 AP) → {格里的真实内容: 去掉格名之后的文字}
        for controller, view, options in decisions(5, stop=after_round(5)):
            truth = controller.engine.state.tiles
            for option in options:
                tile = option.action.target_tile
                if option.action.kind not in RISKY or tile is None or view["tiles"][tile]["cleared"]:
                    continue
                unit = vm.unit_of(view, option.action.unit_id)
                key = (option.action.kind, unit["name"] if unit else None, vm.cost_text(option), int(view["you"]["ap"]))
                content = str(truth[tile].content_kind)
                groups.setdefault(key, {}).setdefault(content, without_tile_names(battle_text.describe(option, view)))
        compared = [group for group in groups.values() if len(group) > 1]
        self.assertTrue(compared, "前 5 轮里没有出现'同一个单位、同一种费用，去探两格内容不同的暗格'")
        for group in compared:
            self.assertEqual(len(set(group.values())), 1, group)
        self.assertGreaterEqual(len(set(content for group in groups.values() for content in group)), 3)   # 空格、道具、碎片、休眠的敌人……

    def test_end_asks_first_and_says_the_ap_left_is_lost(self):
        view, options = first_state(5, lambda v: v["meta"]["phase"] == "ACTION" and int(v["you"]["ap"]) >= 3)[1:]
        end = next(o for o in options if o.action.kind == ActionKind.END)
        text = battle_text.describe(end, view)
        self.assertIn("剩 %d AP" % int(view["you"]["ap"]), text)
        self.assertIn("剩下的 AP 不保留", text)

    def test_pick_line_names_the_tile_and_the_route(self):
        for _controller, view, options in decisions(5):
            moves = [o for o in options if o.action.kind == ActionKind.MOVE and len(o.action.path) >= 2]
            if moves:
                break
        self.assertTrue(moves)
        line = battle_text.pick_line(moves[0], view)
        self.assertIn("移动到 %s" % tile_name(int(moves[0].action.path[-1])), line)
        self.assertIn("路线 %s" % " → ".join(tile_name(int(t)) for t in moves[0].action.path), line)
        self.assertIn(vm.cost_text(moves[0]), line)

    def test_enemy_lines_say_only_what_the_view_knows(self):
        view = first_state(5, lambda v: any(r["visible"] for r in v["enemy_units"]))[1]
        visible = next(r for r in view["enemy_units"] if r["visible"] and r["position"] is not None)
        lines = battle_text.enemy_lines(view, int(visible["position"]))
        self.assertTrue(lines)
        self.assertIn(visible["name"] if visible["species_known"] else "身份未知", lines[0])
        self.assertEqual("HP" in "\n".join(lines), bool(visible["stats"]))
        empty = next(i["id"] for i in view["tiles"] if i["occupant"] is None)
        self.assertEqual(battle_text.enemy_lines(view, empty), [])

    def test_the_bubble_says_how_much_ap_is_left_after_an_action_that_costs_ap(self):
        """花 AP 的行动：气泡里写明做完之后本轮还剩多少 AP（费用是含疲劳的最终费用）；免费的行动不写。"""
        costly = free = 0
        for _controller, view, options in decisions(5, stop=after_round(4)):
            for option in options:
                if option.action.kind in (ActionKind.END, ActionKind.CHOOSE):
                    continue
                text = battle_text.describe(option, view)
                if int(option.ap) > 0:
                    self.assertIn("%s，之后剩 %d AP" % (vm.cost_text(option), int(view["you"]["ap"]) - int(option.ap)), text)
                    costly += 1
                else:
                    self.assertNotIn("之后剩", text)
                    free += 1
        self.assertGreater(costly, 100)
        self.assertGreater(free, 0)                                          # 被强化降为免费的行动确实出现过

    def test_hover_text_names_terrain_and_fields_in_chinese(self):
        """悬停一格看到的情报是给人看的中文，不是投影里的英文键（grass、wet……）。"""
        view = first_state(5, lambda v: v["meta"]["phase"] == "ACTION")[1]
        self.assertEqual([vm.tile_intel_text(view, tile) for tile in (30, 38, 12)],
                         ["D4 · 水域  已清理", "C5 · 遗迹  已清理", "D2 · 草丛  未知：只知道地形"])
        shown = "\n".join(vm.tile_intel_text(view, tile) for tile in range(81))
        for key in vm.TERRAIN_NAMES:
            self.assertNotRegex(shown, r"· %s\b" % key, key)
        for terrain in set(info["terrain"] for info in view["tiles"]):
            self.assertIn("· %s" % vm.TERRAIN_NAMES[terrain], shown)
        wet = first_state(3, lambda v: any(info["field"] for info in v["tiles"]))[1]
        tile = next(info for info in wet["tiles"] if info["field"])
        self.assertIn("场地：潮湿", vm.tile_intel_text(wet, tile["id"]))
        self.assertNotIn("wet", vm.tile_intel_text(wet, tile["id"]))

    def test_visible_enemy_statuses_are_written_in_chinese(self):
        view = first_state(5, lambda v: any(r["visible"] for r in v["enemy_units"]))[1]
        record = next(r for r in view["enemy_units"] if r["visible"] and r["position"] is not None)
        record["statuses"] = [{"kind": "burn", "remaining": 1}, {"kind": "leech", "remaining": 2}]
        self.assertIn("异常：灼烧、寄生", "\n".join(battle_text.enemy_lines(view, int(record["position"]))))

    def test_every_card_says_what_it_does_and_the_text_comes_from_the_rule_data(self):
        """用卡 / 学习机 / 弃牌转换：气泡第一行是"哪张牌 → 用在谁身上"，第二行是这张牌的说明——
        说明来自卡牌数据里的 desc（规则书 §6、§7），投影原样带给界面。三种用法都核对到，
        连"技能槽满了、学习机要替换掉一个技能"的情况也是。"""
        rules, seen, replaced = registry(), set(), 0
        for seed, script, factory in ((5, SCRIPT, RuleAgent), (24, CuriousAgent(), CuriousAgent),
                                      (15, CuriousAgent(), CuriousAgent)):
            for _controller, view, options in decisions(seed, script=script, factory=factory, stop=after_round(8)):
                for option in options:
                    kind = option.action.kind
                    if kind not in battle_text.CARD_KINDS:
                        continue
                    card = next(c for c in view["you"]["hand"] if c["instance"] == option.action.card_instance_id)
                    self.assertEqual(card["desc"], rules.cards[card["id"]].desc)
                    bubble = battle_text.describe(option, view)
                    title, note = bubble.split("\n")[:2]
                    unit = vm.unit_of(view, option.action.unit_id)
                    if unit is not None:
                        self.assertTrue(title.startswith("%s → %s · " % (card["name"], unit["name"])), bubble)
                    if kind == ActionKind.DISCARD_FOR_ENERGY:
                        self.assertEqual(note, battle_text.DISCARD_NOTE)
                    else:
                        self.assertTrue(note.startswith(card["desc"]), bubble)
                    replaced += "；替换掉「" in note
                    seen.add(kind.name)
        self.assertEqual(seen, {"PLAY_CARD", "LEARN", "DISCARD_FOR_ENERGY"})
        self.assertGreater(replaced, 0)

    def test_identified_tiles_and_hand_tooltips_are_written_in_chinese(self):
        """投影里给的是英文键（smoke_bomb、voltorb、consumable……）：显示给人看的一律是中文名。"""
        rules = registry()
        view = first_state(5, lambda v: any("item" in (i.get("intel") or {}) for i in v["tiles"]))[1]
        info = next(i for i in view["tiles"] if "item" in (i.get("intel") or {}))
        text = vm.tile_intel_text(view, info["id"])
        self.assertIn("道具：%s" % rules.cards[info["intel"]["item"]].name, text)       # 识别到是哪一张牌
        self.assertNotIn(info["intel"]["item"], text)
        changed = json.loads(json.dumps(view))
        dark = next(i for i in changed["tiles"] if not i["cleared"] and i["occupant"] is None and i["own_unit"] is None
                    and not (i.get("intel") or {}).get("unit_token"))
        dark["intel"] = {"level": "L3", "contacted": False, "clue": None, "kind": "voltorb", "trap": "voltorb"}
        self.assertIn("危险：雷电球", vm.tile_intel_text(changed, dark["id"]))
        self.assertNotIn("voltorb", vm.tile_intel_text(changed, dark["id"]))
        dark["intel"] = {"level": "L2", "contacted": False, "clue": None, "kind": "danger"}    # 只识别到"危险"
        self.assertIn("危险：类别未知", vm.tile_intel_text(changed, dark["id"]))
        self.assertEqual(set(vm.CARD_KIND_NAMES), set(card.kind.name.lower() for card in rules.cards.values()))
        for hand_card in view["you"]["hand"]:
            self.assertTrue(vm.card_text(hand_card).startswith("种类：%s\n%s" % (
                vm.CARD_KIND_NAMES[hand_card["kind"]], rules.cards[hand_card["id"]].desc)), vm.card_text(hand_card))

    def test_evolution_and_link_choices_are_named_after_the_skill_and_the_link(self):
        """选择框里的"进化为 X（新技能 …）""链接「…」"写的是技能与链接的名字，不是它们的 ID
        （以前会写出 close_combat、grow_together）。"""
        rules, seen = registry(), set()
        for seed, script, factory in ((5, SCRIPT, RuleAgent), (24, CuriousAgent(), CuriousAgent),
                                      (15, CuriousAgent(), CuriousAgent)):
            for _controller, view, options in decisions(seed, script=script, factory=factory):
                for option in options:
                    kind = option.action.kind
                    if kind == ActionKind.EVOLVE:
                        unit = vm.unit_of(view, option.action.unit_id)
                        target = next(e for e in unit["evolves"] if e["to"] == option.action.route)
                        self.assertIn("新技能 %s" % rules.skills[target["new_skill"]].name, vm.option_detail(option, view))
                        seen.add("evolve")
                    elif kind == ActionKind.LINK:
                        link = rules.fusions[option.action.route]
                        self.assertIn("链接「%s」：%s ↔ %s——%s" % (
                            link.name, vm.unit_of(view, option.action.unit_id)["name"],
                            vm.unit_of(view, option.action.target_unit)["name"], link.desc), vm.option_detail(option, view))
                        seen.add("link")
                    if kind not in (ActionKind.END, ActionKind.CHOOSE):
                        shown = battle_text.describe(option, view) + battle_text.pick_line(option, view)
                        self.assertEqual(sorted(set(WORD.findall(shown)) - ALLOWED), [], shown)   # 没有内部名字
        self.assertEqual(seen, {"evolve", "link"})

    def test_the_players_own_augments_and_link_can_be_looked_up_again(self):
        """选过的强化、建立的链接随时能回看：名字、规则数据里的说明、指定给了谁。
        顶栏里写的强化个数与"已链接"是公开信息，双方看到的彼此一致。"""
        rules, seen, base = registry(), set(), None
        for controller, view, _options in decisions(24, script=CuriousAgent(), factory=CuriousAgent):
            you, lines = view["you"], vm.own_powers_lines(view)
            base = base or (view if you["augments"] else None)
            picked = [line for line in lines if line.startswith("· ")]
            self.assertEqual(picked + [line for line in lines if line.startswith("链接")], lines)
            self.assertEqual(len(picked), len(you["augments"]))
            for augment_id, line in zip(you["augments"], picked):
                augment = rules.augments[augment_id]
                named = [vm.unit_of(view, unit_id)["name"] for unit_id in you["augment_targets"].get(augment_id, [])]
                self.assertEqual(line, "· %s：%s%s" % (augment.name, augment.desc,
                                                     "（指定给 %s）" % "、".join(named) if named else ""))
                seen.add("designated" if named else "plain")
            fusion = you["fusion"]
            if fusion is not None:
                link = rules.fusions[fusion["link_id"]]
                self.assertEqual(lines[-1], "链接「%s」：%s ↔ %s —— %s" % (
                    link.name, vm.unit_of(view, fusion["unit_a"])["name"],
                    vm.unit_of(view, fusion["unit_b"])["name"], link.desc))
                seen.add("link")
            theirs = controller.engine.view_for(1 - int(view["meta"]["viewer"]))
            self.assertEqual(vm.public_powers(you), " · 强化 %d%s" % (
                len(you["augments"]), " · 已链接" if fusion is not None else ""))
            self.assertEqual(vm.public_powers(theirs["opponent"]), vm.public_powers(you))      # 对方眼里的我：同样两个数
            if not you["augments"] and fusion is None:
                self.assertEqual(lines, [])
        self.assertEqual(seen, {"plain", "link"})
        # 指定给单位的强化（孤高王者、最终共鸣）：这一局里没有选到，摆一个出来核对写法
        designated = json.loads(json.dumps(base))
        first = designated["you"]["augments"][0]
        units = designated["own_units"][:2]
        designated["you"]["augment_targets"][first] = [unit["id"] for unit in units]
        self.assertTrue(vm.own_powers_lines(designated)[0].endswith("（指定给 %s）" % "、".join(u["name"] for u in units)))
        self.assertEqual(vm.public_powers({"augment_count": 3, "link_established": False}), " · 强化 3")
        self.assertEqual(vm.public_powers({"augments": [], "fusion": {"link_id": "x"}}), " · 强化 0 · 已链接")


class TestResultText(unittest.TestCase):
    def test_headline_names_the_winner_the_route_and_how(self):
        cases = (
            ({"winner": 0, "route": "ace", "reason": "RITUAL", "finished_round": 11},
             "蓝方 获胜 · 路线「王牌觉醒」：第 11 轮完成仪式"),
            ({"winner": 1, "route": "hegemony", "reason": "RITUAL", "finished_round": 9},
             "红方 获胜 · 路线「遗迹霸权」：第 9 轮完成仪式"),
            ({"winner": 1, "route": "annihilation", "reason": "ANNIHILATION", "finished_round": 7},
             "红方 获胜 · 全灭：对方全部单位被击倒（第 7 轮）"),
            ({"winner": None, "route": "annihilation", "reason": "MUTUAL_ANNIHILATION", "finished_round": 7},
             "平局 · 双方全部单位同时被击倒（第 7 轮）"),
            ({"winner": 0, "route": "suppression", "reason": "RITUAL_SURVIVORS", "finished_round": 11},
             "蓝方 获胜 · 双方的仪式在同一轮到期，分出高下：终局分相同，存活单位数更多（第 11 轮）"),
            ({"winner": None, "route": None, "reason": "RITUAL_DRAW", "finished_round": 10},
             "平局 · 双方的仪式在同一轮到期，分出高下：终局分、存活单位数、剩余 HP 总和全部相同（第 10 轮）"),
            ({"winner": 0, "route": None, "reason": "FINAL_VP", "finished_round": 12},
             "蓝方 获胜 · 终局分更高（第 12 轮结束仍无胜者，比较终局分）"),
            ({"winner": 1, "route": None, "reason": "FINAL_HP", "finished_round": 12},
             "红方 获胜 · 终局分与存活单位数都相同，剩余 HP 总和更多（第 12 轮结束仍无胜者，比较终局分）"),
            ({"winner": None, "route": None, "reason": "FINAL_DRAW", "finished_round": 12},
             "平局 · 终局分、存活单位数、剩余 HP 总和全部相同（第 12 轮结束仍无胜者，比较终局分）"),
        )
        for result, expected in cases:
            with self.subTest(reason=result["reason"]):
                self.assertEqual(result_text.headline(result), expected)

    def test_tables_add_up_and_match_the_spectator_view(self):
        spec = play(5).spectator_view()
        result = spec["result"]
        rows = result_text.vp_table(result)
        self.assertEqual([row[0] for row in rows], [text for _key, text in result_text.vp_rows()])
        for side in (0, 1):
            self.assertEqual(sum(int(row[side + 1]) for row in rows[:-1]), int(result["vp"][side]["total"]))
            self.assertEqual(rows[-1][side + 1], str(int(result["vp"][side]["total"])))
        stats, notes = result_text.stat_table(spec)
        self.assertEqual(([len(row) for row in stats], len(stats)), ([6] * 11, 11))
        half = len(stats)
        for index, (_title, key) in enumerate(result_text.STAT_ROWS):
            row, column = (index, 1) if index < half else (index - half, 4)
            self.assertEqual([stats[row][column], stats[row][column + 1]],
                             [str(int(player["stats"][key])) for player in spec["players"]])
        last = len(result_text.STAT_ROWS) + 3 - half                                     # "强化"那一行并排之后排在哪
        self.assertEqual([stats[last + offset][3] for offset in range(3)], ["强化", "AP 消耗", "存活 RP"])
        tail_title, tail_key = result_text.STAT_ROWS[len(stats) - 1]                     # 左边那块的最后一行
        self.assertEqual((stats[-1][:3], stats[-1][3:]), (
            [tail_title] + [str(int(player["stats"][tail_key])) for player in spec["players"]], ["", "", ""]))   # 21 项分两块：右边那块少一行
        for owner, column in ((0, 4), (1, 5)):                                           # 右边那块：蓝方在第 4 列、红方在第 5 列
            player = spec["players"][owner]
            spent = player["stats"]["ap_spent"]
            self.assertEqual(stats[last][column], "%d 个" % len(player["augment_details"]))
            self.assertEqual(stats[last + 1][column], str(sum(int(v) for v in spent.values())))
            self.assertEqual(stats[last + 2][column], str(sum(
                int(u["rp"]) for u in spec["units"] if int(u["owner"]) == owner and u["life"] != "DEFEATED")))
            self.assertEqual(notes[(last, column)], "、".join(                          # 悬停才看的长文字
                a["name"] for a in player["augment_details"]))
            self.assertEqual(notes[(last + 1, column)], result_text.ap_text(player))
        self.assertEqual(sorted(notes), [(last, 4), (last, 5), (last + 1, 4), (last + 1, 5)])
        units = dict((int(u["id"]), u) for u in spec["units"])
        evolved = 0
        for owner in (0, 1):
            roster = result_text.roster_rows(spec, owner)
            self.assertEqual((len(roster), [len(row) for row in roster]), (6, [6] * 6))
            self.assertTrue(all(row[0] and row[2] for row in roster))
            for slot, row in zip(spec["players"][owner]["roster"], roster):
                unit = units[int(slot["unit_id"])]
                if int(unit["stage"]) == 0:
                    self.assertEqual(row[0], unit["name"])
                else:
                    self.assertEqual(row[0], "%s ← %s" % (unit["name"], slot["name"]))    # 现在的名字 ← 选秀时的名字
                    evolved += 1
        self.assertTrue(evolved, "这一局里没有任何单位进化过，进化后的写法没有被核对到")

    def test_the_scoring_rules_in_the_table_are_written_from_the_ruleset(self):
        """终局分拆分表里的规则文字（几分一只、几分一座、王牌的 RP 门槛）取自规则集：改了规则集，文字跟着变。"""
        rules = registry().ruleset
        texts = [text for _key, text in result_text.vp_rows()]
        for expected in ("击倒敌人（%d 分/只）" % int(rules.vp["ko"]), "稳定控制遗迹（%d 分/座）" % int(rules.vp["relic"]),
                         "找到系统伙伴（%d 分/只）" % int(rules.vp["partner_found"]),
                         "有存活单位 RP ≥ %d（%d 分）" % (int(rules.victory["ace"]["rp"]), int(rules.vp["ace_bonus"])),
                         "控制敌方核心（%d 分）" % int(rules.vp["enemy_core"]), "合计"):
            self.assertIn(expected, texts)
        self.assertEqual([key for key, _text in result_text.vp_rows()], list(result_text.VP_ITEMS))
        raw = json.loads((ROOT / "nexus" / "core" / "data" / "json" / "ruleset.json").read_text(encoding="utf-8"))
        raw["vp"]["ko"], raw["victory"]["ace"]["rp"] = 5, 9

        class Moved(object):
            ruleset = Ruleset(raw)
        with mock.patch.object(result_text, "get_registry", lambda: Moved()):
            texts = [text for _key, text in result_text.vp_rows()]
        self.assertIn("击倒敌人（5 分/只）", texts)
        self.assertIn("有存活单位 RP ≥ 9（3 分）", texts)
        self.assertNotIn("击倒敌人（3 分/只）", texts)

    def test_every_statistic_the_spec_lists_is_shown_with_its_breakdown(self):
        """规格书 §15：统计要有轮数、动作数、各类 AP 消耗、探索收益、唤醒数量、进化 / 辉石次数、伤害、击杀、
        强化选择、CP、RP、胜利路线。表里放不下的两项（强化选择、各类 AP 消耗）写在每一方阵容下面的明细里：
        强化的名字取自规则数据；AP 按行动种类拆开，用的中文名与行动栏一致，加起来等于合计；没花过 AP 的只说"没有花过 AP"。"""
        spec = play(5).spectator_view()
        stats, _notes = result_text.stat_table(spec)
        titles = [row[0] for row in stats] + [row[3] for row in stats]
        for title in ("命令数", "探索次数", "发现道具", "发现碎片", "发现裂隙", "触发陷阱", "唤醒伙伴", "进化", "装备辉石",
                      "造成伤害", "承受伤害", "击倒", "最终 CP", "强化", "AP 消耗", "存活 RP"):
            self.assertIn(title, titles)
        rules = registry()
        for owner in (0, 1):
            player = spec["players"][owner]
            lines = result_text.detail_lines(spec, owner)
            self.assertEqual(lines[0], "强化选择：" + "、".join(
                rules.augments[a["id"]].name for a in player["augment_details"]))
            self.assertTrue(lines[0].split("：", 1)[1])                                   # 第 2 轮的三选一之后人人都拿到过强化
            breakdown, spent = result_text.ap_breakdown(player), player["stats"]["ap_spent"]
            self.assertEqual(sorted(ap for _name, ap in breakdown), sorted(int(v) for v in spent.values() if int(v) > 0))
            names = [name for name, _ap in breakdown]
            self.assertTrue(set(names) <= set(vm.ACTION_NAMES.values()) and len(set(names)) == len(names))
            self.assertTrue({"移动", "技能"} <= set(names), names)                          # 一整局里肯定移动过、放过技能
            self.assertEqual(lines[1], "AP 消耗合计 %d：%s" % (sum(ap for _n, ap in breakdown), result_text.ap_text(player)))
            self.assertEqual(sorted(set(WORD.findall("\n".join(lines))) - ALLOWED), [])   # 没有内部名字（SKILL、MOVE……）
        bare = json.loads(json.dumps(spec))
        for player in bare["players"]:
            player["stats"]["ap_spent"], player["augment_details"] = {}, []
        self.assertEqual(result_text.detail_lines(bare, 0), ["强化选择：没有拿到强化", "没有花过 AP"])
        self.assertEqual(result_text.ap_text(bare["players"][0]), "没有花过 AP")
        moved = json.loads(json.dumps(spec))
        moved["players"][0]["stats"]["ap_spent"], moved["players"][0]["augment_details"] = (
            {"SKILL": 9, "MOVE": 12, "SCOUT": 0}, [])
        self.assertEqual(result_text.ap_text(moved["players"][0]), "移动 12、技能 9")        # 没花过 AP 的种类不列
        self.assertEqual([row[4] for row in result_text.stat_table(moved)[0]][7:10],         # 右边那块的最后三行：蓝方
                         ["0 个", "21", str(result_text.surviving_rp(moved, 0))])


class TestSettings(unittest.TestCase):
    def test_defaults_and_bad_values(self):
        self.assertEqual(Settings().to_dict(), dict((key, value) for key, (value, _kind) in DEFAULTS.items()))
        broken = Settings({"animations": "yes", "animation_speed": 99, "log_font_size": "big", "intercept_default": [True],
                           "developer_menu": 1, "stranger": 5})
        self.assertEqual((broken.animations, broken.animation_speed, broken.log_font_size, broken.intercept_default),
                         (True, 3.0, 10, [True, True]))
        self.assertTrue(broken.developer_menu)                                            # 整数 1 当作开
        self.assertEqual(Settings({"animation_speed": 0.1}).animation_speed, 0.5)
        self.assertIsNot(Settings().intercept_default, Settings().intercept_default)      # 各自一份，改了不串

    def test_a_missing_or_damaged_file_means_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertEqual(Settings.load(path).to_dict(), Settings().to_dict())
            for text in ("{ not json", "[1, 2]", "", '{"animations": false, "surprise": 1}'):
                path.write_text(text, encoding="utf-8")
                loaded = Settings.load(path)
                self.assertEqual(loaded.animations, not text.startswith('{"animations": false'))   # 读得懂的那一项照用
                self.assertEqual(loaded.log_font_size, 10)
                self.assertFalse(hasattr(loaded, "surprise"))

    def test_save_then_load_round_trip_in_a_given_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.json"
            settings = Settings({"log_font_size": 12, "fast_handoff": True})
            self.assertEqual(settings.save(path), path)
            self.assertEqual(Settings.load(path).to_dict(), settings.to_dict())
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), settings.to_dict())
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["s.json"])          # 没有留下半截的临时文件

    def test_the_default_file_is_saves_settings_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            original = settings_module.SETTINGS_FILE
            settings_module.SETTINGS_FILE = path
            try:
                Settings({"developer_menu": True}).save()
                self.assertTrue(Settings.load().developer_menu)
            finally:
                settings_module.SETTINGS_FILE = original
        self.assertEqual((settings_module.SETTINGS_FILE.parent.name, settings_module.SETTINGS_FILE.name),
                         ("saves", "settings.json"))
        self.assertEqual(save_service.SAVE_DIR, settings_module.SETTINGS_FILE.parent)    # 与存档放在同一个运行期目录


if __name__ == "__main__":
    unittest.main()
