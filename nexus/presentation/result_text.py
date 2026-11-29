"""结算屏的文字表（不依赖 Qt）：一句话结论、终局分拆分、对局统计、双方阵容与各自的明细。

数据全部来自对局结束后的全知视图（`MatchController.spectator_view`）。这里只做排版，不做任何判断。

规格书 §15 要求的统计在这里都有落点：轮数（结算屏的说明行）、动作数（命令数）、各类 AP 消耗（``ap_breakdown``）、
探索收益（道具 / 碎片 / 裂隙 / 陷阱）、唤醒数量、进化 / 辉石次数、伤害、击杀、强化选择（``detail_lines``）、CP、RP、
胜利路线（``headline``）。
"""

from typing import Any, Dict, List, Tuple

from ..core.constants import tile_name
from ..core.enums import ActionKind
from .view_model import ACTION_NAMES, ROLE_NAMES, get_registry, side_name

ROUTE_TEXT = {"ace": "王牌觉醒", "resonance": "团队共鸣", "hegemony": "遗迹霸权", "suppression": "战场压制",
              "annihilation": "全灭"}
#: 分出高下的依据（引擎的 reason 去掉 `FINAL_` / `RITUAL_` 前缀之后的那一段）
LEVEL_TEXT = {
    "VP": "终局分更高",
    "SURVIVORS": "终局分相同，存活单位数更多",
    "HP": "终局分与存活单位数都相同，剩余 HP 总和更多",
    "DRAW": "终局分、存活单位数、剩余 HP 总和全部相同",
}
LIFE = {"ACTIVE": "存活", "DORMANT": "休眠", "DEFEATED": "击倒"}
#: 终局分的计分项，顺序就是表里的行；最后一项是合计
VP_ITEMS = ("ko", "relic", "unit_rp3", "partner_found", "ace_bonus", "enemy_core", "total")
#: (统计项, ``PlayerStats`` 里的字段)
STAT_ROWS = (
    ("命令数", "commands"), ("探索次数", "explores"), ("发现道具", "items_found"), ("发现碎片", "fragments_found"),
    ("发现裂隙", "rifts_found"), ("触发陷阱", "traps_triggered"), ("唤醒伙伴", "awakens"), ("进化", "evolves"),
    ("装备辉石", "eviolites"), ("造成伤害", "damage_dealt"), ("承受伤害", "damage_taken"), ("治疗", "heals"),
    ("击倒", "kills"), ("反击", "counters"), ("拦截", "intercepts"),
)


def headline(result: Dict[str, Any]) -> str:
    """一句话结论：谁赢、走哪条路线、怎么赢的。

    引擎给出的结束方式（``reason``）：`ANNIHILATION` 全灭、`MUTUAL_ANNIHILATION` 双方同时全灭、`RITUAL` 一方的仪式到期、
    `RITUAL_<依据>` 双方的仪式同一轮到期、`FINAL_<依据>` 第 12 轮仍无胜者。依据见 ``LEVEL_TEXT``。
    """
    who = "平局" if result["winner"] is None else "%s 获胜" % side_name(result["winner"])
    route, reason, last = result["route"], str(result["reason"]), int(result["finished_round"])
    if reason == "ANNIHILATION":
        return "%s · 全灭：对方全部单位被击倒（第 %d 轮）" % (who, last)
    if reason == "MUTUAL_ANNIHILATION":
        return "平局 · 双方全部单位同时被击倒（第 %d 轮）" % last
    if reason == "RITUAL":
        return "%s · 路线「%s」：第 %d 轮完成仪式" % (who, ROUTE_TEXT.get(route or "", route or ""), last)
    if reason.startswith("RITUAL_"):
        return "%s · 双方的仪式在同一轮到期，分出高下：%s（第 %d 轮）" % (who, LEVEL_TEXT[reason[len("RITUAL_"):]], last)
    return "%s · %s（第 12 轮结束仍无胜者，比较终局分）" % (who, LEVEL_TEXT[reason[len("FINAL_"):]])


def vp_rows() -> List[Tuple[str, str]]:
    """(终局分里的键, 计分项连同规则)。规则里的分数取自规则集，不在这里写死。"""
    rules = get_registry().ruleset
    vp, ace = rules.vp, int(rules.victory["ace"]["rp"])
    return [
        ("ko", "击倒敌人（%d 分/只）" % int(vp["ko"])),
        ("relic", "稳定控制遗迹（%d 分/座）" % int(vp["relic"])),
        ("unit_rp3", "激活存活单位 RP ≥ 3（%d 分/只）" % int(vp["unit_rp3"])),
        ("partner_found", "找到系统伙伴（%d 分/只）" % int(vp["partner_found"])),
        ("ace_bonus", "有存活单位 RP ≥ %d（%d 分）" % (ace, int(vp["ace_bonus"]))),
        ("enemy_core", "控制敌方核心（%d 分）" % int(vp["enemy_core"])),
        ("total", "合计"),
    ]


def vp_table(result: Dict[str, Any]) -> List[List[str]]:
    """终局分拆分：每行 = 计分项与规则、蓝方、红方。"""
    return [[text, str(int(result["vp"][0].get(key, 0))), str(int(result["vp"][1].get(key, 0)))]
            for key, text in vp_rows()]


def _augment_names(player: Dict[str, Any]) -> str:
    return "、".join(augment["name"] for augment in player["augment_details"]) or "—"


def ap_breakdown(player: Dict[str, Any]) -> List[Tuple[str, int]]:
    """这一方花掉的 AP 按行动种类拆开：[(行动的中文名, AP)]。只列花过的，顺序是行动种类的固定顺序。"""
    spent = player["stats"]["ap_spent"]
    return [(ACTION_NAMES[kind], int(spent[kind.name])) for kind in ActionKind
            if int(spent.get(kind.name, 0)) > 0]


def ap_text(player: Dict[str, Any]) -> str:
    """"技能 14、移动 12、强袭 9……"；一点 AP 都没花过时是"没有花过 AP"。"""
    return "、".join("%s %d" % pair for pair in ap_breakdown(player)) or "没有花过 AP"


def surviving_rp(spec: Dict[str, Any], owner: int) -> int:
    """还活着（含休眠）的单位身上的 RP 合计，与批量统计（``tools/ai_batch.py``）里的 ``rp`` 同一个口径：
    死者不再获得 RP，击倒的单位不计。"""
    return sum(int(unit["rp"]) for unit in spec["units"] if int(unit["owner"]) == owner and unit["life"] != "DEFEATED")


def stat_table(spec: Dict[str, Any]) -> Tuple[List[List[str]], Dict[Tuple[int, int], str]]:
    """对局统计。统计项有 21 项，左右两块并排免得表太长：每行 = 统计项、蓝方、红方、统计项、蓝方、红方。
    返回 (行, 带附注的格)：附注是悬停才看得到的长文字（双方拿了哪些强化、AP 花在了哪几类行动上）。"""
    first, second = spec["players"]
    rows = [[title, str(int(first["stats"][key])), str(int(second["stats"][key]))] for title, key in STAT_ROWS]
    rows += [["最终 CP", str(int(first["cp"])), str(int(second["cp"]))],
             ["剩余碎片", str(int(first["fragments"])), str(int(second["fragments"]))],
             ["剩余手牌", str(len(first["hand"])), str(len(second["hand"]))],
             ["强化", "%d 个" % len(first["augment_details"]), "%d 个" % len(second["augment_details"])],
             ["AP 消耗", str(sum(ap for _name, ap in ap_breakdown(first))),
              str(sum(ap for _name, ap in ap_breakdown(second)))],
             ["存活 RP", str(surviving_rp(spec, 0)), str(surviving_rp(spec, 1))]]
    half = (len(rows) + 1) // 2
    merged = [rows[index] + (rows[index + half] if index + half < len(rows) else ["", "", ""])
              for index in range(half)]
    last_block_row = len(rows) - 3 - half          # "强化"那一行在并排的表里排第几行；它后面是 "AP 消耗"、"存活 RP"
    # 附注挂在右边那块的后两行上：第 4 列是蓝方、第 5 列是红方（左边那块的第 4、5 列是另一项统计，别挂错）
    notes = {(last_block_row, 4): _augment_names(first), (last_block_row, 5): _augment_names(second),
             (last_block_row + 1, 4): ap_text(first), (last_block_row + 1, 5): ap_text(second)}
    return merged, notes


def detail_lines(spec: Dict[str, Any], owner: int) -> List[str]:
    """结算屏上每一方阵容下面的两行明细：拿了哪些强化、AP 花在了哪几类行动上（规格书 §15 统计里的
    "强化选择"与"各类 AP 消耗"——表里放不下，直接写在这里，不用悬停才看得到）。"""
    player = spec["players"][owner]
    names = [augment["name"] for augment in player["augment_details"]]
    spent = ap_breakdown(player)
    return [
        "强化选择：" + ("、".join(names) if names else "没有拿到强化"),
        "AP 消耗合计 %d：%s" % (sum(ap for _name, ap in spent), ap_text(player)) if spent else "没有花过 AP",
    ]


def roster_rows(spec: Dict[str, Any], owner: int) -> List[List[str]]:
    """一方完整阵容的真实情况：单位、定位、状态、最终位置、XP、RP。
    进化过的单位写成"现在的名字 ← 选秀时的名字"（简短，列宽放得下）。"""
    units = dict((int(u["id"]), u) for u in spec["units"])
    rows = []  # type: List[List[str]]
    for slot in spec["players"][owner]["roster"]:
        unit = units[int(slot["unit_id"])]
        name = unit["name"] if int(unit["stage"]) == 0 else "%s ← %s" % (unit["name"], slot["name"])
        where = "—" if unit["position"] is None else tile_name(int(unit["position"]))
        rows.append([name, ROLE_NAMES.get(unit["role"], unit["role"]), LIFE.get(unit["life"], unit["life"]),
                     where, str(int(unit["xp"])), str(int(unit["rp"]))])
    return rows
