"""情报手册的文字（规格书 §13：对局屏要显示"情报手册"）。不依赖 Qt。

两部分：
- ``intel_summary``：这位观看者自己的情报概况——还暗着的格里，未知、只有线索、已识别各多少格。它随对局
  变化，只统计这位玩家自己的投影，是他的私有信息：换观看者之前要清掉（``HandbookView.clear``）
- ``board_rules_lines``、``reference_sections``、``status_lines``：地形 / 场地 / 天气的作用，情报等级、胜利条件、
  行动经济、异常状态。内容是规则书的公开规则，数值取自规则集；谁看、什么时候看都一样，不含任何一方的私有信息

棋盘上各个标记的含义由界面层按绘制时用的表生成（``panels/handbook_view.py``），这里不另抄一份。
"""

from typing import Any, Dict, List, Tuple

from ..core.constants import tile_name
from ..core.enums import ActionKind, StatusKind
from .view_model import STATUS_NAMES

Section = Tuple[str, List[str]]


def intel_counts(view: Dict[str, Any]) -> Dict[str, int]:
    """这份投影里的格：还暗着的按情报分三类（未知 / 只有线索 / 已识别），其余算"已经打开"——
    已清理，或者上面有单位（己方伙伴、看得见的敌人、已识别的敌方休眠单位）。"""
    counts = {"unknown": 0, "clue": 0, "identified": 0, "open": 0}  # type: Dict[str, int]
    for info in view["tiles"]:
        intel = info.get("intel") or {}
        if info["cleared"] or info["occupant"] is not None or info["own_unit"] is not None or intel.get("unit_token"):
            counts["open"] += 1
        elif intel.get("level") == "L1":
            counts["clue"] += 1
        elif intel.get("level") in ("L2", "L3"):
            counts["identified"] += 1
        else:
            counts["unknown"] += 1
    return counts


def intel_summary(view: Dict[str, Any]) -> str:
    """情报手册的第一行：这位玩家自己的情报概况。"""
    counts = intel_counts(view)
    dark = counts["unknown"] + counts["clue"] + counts["identified"]
    return ("你的情报（只有你自己知道）：还暗着的格 %d——未知 %d · 只有线索 %d · 已识别 %d；"
            "其余 %d 格已经打开（已清理，或上面有单位）" % (
                dark, counts["unknown"], counts["clue"], counts["identified"], counts["open"]))


def _ap_schedule_text(schedule, max_rounds: int) -> str:
    """"第 1–3 轮每轮 6 AP，第 4–7 轮每轮 7 AP，……"：每一档从它的 from_round 到下一档的前一轮。"""
    parts = []
    for index, entry in enumerate(schedule):
        start = int(entry["from_round"])
        end = int(schedule[index + 1]["from_round"]) - 1 if index + 1 < len(schedule) else int(max_rounds)
        parts.append("第 %d–%d 轮每轮 %d AP" % (start, end, int(entry["ap"])))
    return "，".join(parts)


def board_rules_lines(ruleset) -> List[str]:
    """地形、场地、天气各起什么作用（规则书 §2、§7.2），格名与数字取自规则集。"""
    relics = "、".join(tile_name(int(tile)) for tile in ruleset.relic_tiles)
    cores = [tile_name(int(tile)) for tile in ruleset.core_tiles]
    return [
        "地形的效果：草丛——敌方非相邻且未被标记的单位可以藏身其中；高台——直线技能射程 +1；"
        "水域——只有水行、飞行单位能停留；桥、遗迹（%s）、核心（%s 属于蓝方，%s 属于红方）——普通通行"
        % (relics, cores[0], cores[1]),
        "场地：火焰——进入或轮末固定 %d 点伤害（每单位每轮最多一次）；潮湿——电技能命中潮湿单位时，"
        "向相邻的潮湿敌人传导固定 %d 点伤害（最多一个）；草场——轮末回复 %d HP；烟雾——按草丛隐藏；"
        "冰面——水格可以让陆地单位通过和停留，消失时不合法的单位移到最近的合法空格，没有就击倒。"
        "每格最多一种局部场地，后放的替换先放的；局部场地默认持续 %d 次轮末，烟雾弹的烟雾只到本轮末" % (
            int(ruleset.fire_field_damage), int(ruleset.conduction_damage), int(ruleset.grass_field_heal),
            int(ruleset.field_duration)),
        "天气：同一时间只有一种。晴天火技能威力 +1、水技能 −1；雨天相反，并立即清除火焰。持续多久写在天气卡上。",
    ]


#: 各种异常的作用（规则书 §5.2）；持续几次轮末取自规则集
STATUS_EFFECTS = {
    "burn": "轮末固定 %d 点伤害",
    "poison": "轮末固定 %d 点伤害",
    "electrified": "下次主动技能 +1 EP，触发后解除",
    "bind": "MOV −1（最低 1）",
    "freeze": "不能主动移动",
    "sleep": "不能主动行动或反击，受伤即醒",
    "taunt": "不能使用非伤害技能",
    "weaken": "下次主动伤害 −1，触发后解除",
    "mark": "不能通过草丛、烟雾隐藏",
    "leech": "轮末固定 %d 点伤害，施加者还活着就回复等量 HP",
    "protect": "抵消下一次直接攻击的伤害",
}


def _effect(kind: str, tick: int) -> str:
    """这种异常的作用。文字里带 %d 的（轮末的固定伤害）填入规则集里的数值，其余原样。"""
    text = STATUS_EFFECTS[kind]
    return text % tick if "%d" in text else text


def status_lines(ruleset) -> List[str]:
    def rounds(kind: str) -> int:
        return int(ruleset.status_duration(StatusKind[kind.upper()]))

    lines = ["%s（%d 次轮末）：%s" % (STATUS_NAMES[kind], rounds(kind), _effect(kind, int(ruleset.status_tick_damage)))
             for kind in STATUS_NAMES]
    lines.append("同名状态不叠加，只会刷新时长。冰冻、睡眠解除之后，到下一轮结束为止免疫这两种状态。")
    lines.append("护盾上限 %d，持续到被吸收或本轮结束。警戒：第一个走进四邻的敌人会遭到一次普通反击，"
                 "消耗 %d EP 与本轮的反应次数。" % (int(ruleset.shield_cap), int(ruleset.vigilance_ep)))
    return lines


def reference_sections(ruleset) -> List[Section]:
    """(标题, 段落) 的列表。``ruleset`` 是规则集（公开的规则数据），数值都从它取。"""
    victory, vp = ruleset.victory, ruleset.vp
    ace, resonance, hegemony, suppression = (victory["ace"], victory["resonance"], victory["hegemony"],
                                             victory["suppression"])
    max_rounds = int(ruleset.max_rounds)
    return [
        ("情报等级", [
            "每个玩家独立获得情报；侦察将 L0 → L1 → L2 → L3，不能重复领取资源。",
            "L0 未知：仅地形",
            "L1 感知：线索——生命、能量、电磁、物资，或无明显反应",
            "L2 识别：真实类别、阵营、属性 / 定位（宝可梦）；陷阱只知危险类别",
            "L3 揭示：身份、当前 HP、基础面板、公开技能和装备；未使用学习机、手牌不公开",
            "L1 线索不是唯一对应：电磁可能是电系单位或雷电球；能量可能是裂隙、成长资源或幽灵单位；"
            "生命可能是普通单位或拟态；物资可能是道具；无反应为空。",
            "首次相邻未知格不会自动给免费线索。",
            "视野：激活单位周围曼哈顿 %d 格，无岩壁阻隔。可见范围里的激活敌人至少能识别阵营和位置；"
            "相邻则自动揭示身份。草丛、烟雾里的敌人，除非相邻、被标记或主动暴露，不显示位置。"
            "离开视野后只保留最后已知位置与历史身份，不代表它现在还在那里。" % int(ruleset.vision_range),
        ]),
        ("胜利条件", [
            "宣言是 %d AP 的独立行动，每方同时只有一个；第 %d–%d 轮可以宣言，无需事先选择路线。" % (
                ruleset.cost(ActionKind.DECLARE), int(ruleset.declare_min_round), int(ruleset.declare_max_round)),
            "王牌觉醒：一只存活单位 RP≥%d、至少 %d 类贡献，站在己方稳定控制的中央遗迹；"
            "宣言后该单位须存活并始终留在那里，遗迹保持稳定控制" % (int(ace["rp"]), int(ace["kinds"])),
            "团队共鸣：至少 %d 只激活存活单位 RP≥%d、激活存活单位总 RP≥%d、至少控制 1 座遗迹；"
            "宣言后须持续满足人数、RP 与至少 1 座稳定遗迹" % (
                int(resonance["count"]), int(resonance["unit_rp"]), int(resonance["total_rp"])),
            "遗迹霸权：累计控制积分 CP≥%d，同时稳定控制至少 %d 座遗迹；宣言后须始终至少控制 %d 座遗迹" % (
                int(hegemony["cp"]), int(hegemony["relics"]), int(hegemony["relics"])),
            "战场压制：击倒对方至少 %d 只单位、控制敌方核心；宣言后须持续控制敌方核心"
            % int(suppression["kills"]),
            "全灭：对方全部 %d 只单位被击倒，立即获胜，无需宣言" % int(ruleset.team_size),
            "宣言在第 R 轮发出，须维持到第 R+1 轮结束；条件中途失效即取消，不能自动恢复。宣言及目标对双方公开。"
            "全灭优先于仪式；双方同一节点完成仪式时比较终局分；双方同时全灭则平局。",
            "遗迹数与击倒数是公开的；对方的 RP 只显示公开的下界。",
            "第 %d 轮结束仍无胜者，比较终局分：每击倒敌人 %d 分；每座稳定控制遗迹 %d 分；"
            "每只激活存活且 RP≥3 的单位 %d 分；每找到一只系统随机部署的伙伴 %d 分（区域及中央伙伴，最多 4）；"
            "任一存活激活单位 RP≥%d 额外 %d 分；控制敌方核心 %d 分。平分比较存活单位数，再比较剩余 HP 总和，"
            "仍相同为平局。" % (max_rounds, int(vp["ko"]), int(vp["relic"]), int(vp["unit_rp3"]),
                              int(vp["partner_found"]), int(ace["rp"]), int(vp["ace_bonus"]), int(vp["enemy_core"])),
        ]),
        ("行动经济", [
            "双方轮流各执行一次行动。%s；AP 不跨轮保存。" % _ap_schedule_text(ruleset.ap_schedule, max_rounds),
            "疲劳：每只单位每轮前 %d 次主动行动按基础费用，之后每次 +%d AP。抽卡、天气卡、胜利宣言不归属单位，"
            "不计疲劳；其他指定单位的行动都计。" % (int(ruleset.fatigue_free), int(ruleset.fatigue_extra)),
            "EP 属于单位：初始 %d、上限 %d，每轮开始恢复 %d（第 1 轮不额外恢复）；休眠单位不恢复 EP。" % (
                int(ruleset.ep_initial), int(ruleset.ep_max), int(ruleset.ep_recovery)),
        ]),
        ("异常状态", status_lines(ruleset)),
    ]
