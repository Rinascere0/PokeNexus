"""对局屏的文字（不依赖 Qt）：确认气泡里的行动摘要、敌方单位的已知信息、各类选择的标题。

只把投影与引擎给出的合法命令写成给人看的句子，不做任何规则判断。
风险提示说的是规则书里公开的**可能性**，不透露那一格里实际有什么。
"""

from typing import Any, Dict, List, Optional

from ..core.actions import CommandOption, GameAction
from ..core.constants import tile_name
from ..core.enums import ActionKind as Kind
from ..core.engine.forecast import enemy_record
from .view_model import (
    REPLACE_PREFIX, ROLE_NAMES, STATUS_NAMES, attack_summary, cost_text, option_detail, option_title, skill_of,
    type_text, unit_of)

MOVEMENT_NAMES = {"land": "陆地", "water_walk": "水行", "fly": "飞行", "phase": "穿墙"}

#: 行动之后的一句说明。费用、伤害估计不在这里（它们来自引擎给的命令与预览）。
NOTES = {
    Kind.MOVE: "路上如果撞上还不知道的敌人，会停在前一格；已付的 AP 不退",
    Kind.EXPLORE: "探索暗格：可能找到道具、成长资源或裂隙，也可能撞上休眠的敌人或触发陷阱",
    Kind.MOVE_EXPLORE: "先移动、再探索那格暗格：可能找到道具、成长资源或裂隙，也可能撞上休眠的敌人或触发陷阱",
    Kind.SCOUT: "侦察：把这一格的私人情报提升一级，不触发里面的内容",
    Kind.AWAKEN: "唤醒相邻的休眠伙伴",
    Kind.CHARGE: "蓄力：恢复 EP",
    Kind.GUARD: "警戒：本轮内第一个走进相邻格的敌人会遭到一次反击",
    Kind.CLAIM: "遗迹共鸣：标记控制脚下的遗迹或核心",
    Kind.DRAW: "从牌库抽一张牌，只有你知道是什么",
    Kind.EMERGENCY_WAKE: "紧急唤醒（每局一次）：随机激活一只休眠伙伴并公开",
    Kind.UNEQUIP_EVIOLITE: "取下进化辉石：这一轮它还不能进化",
}
#: 手牌的三种用法。气泡里写"哪张牌 → 用在谁身上"，第二行是这张牌的说明（卡牌数据里的 desc）
CARD_KINDS = (Kind.PLAY_CARD, Kind.LEARN, Kind.DISCARD_FOR_ENERGY)
DISCARD_NOTE = "弃牌转换：这张牌进弃牌堆、不触发卡牌效果，换 1 EP；每方每轮一次"
TARGET_VERB = {
    Kind.MOVE: "移动到", Kind.EXPLORE: "探索", Kind.MOVE_EXPLORE: "移动后探索", Kind.SCOUT: "侦察",
    Kind.AWAKEN: "唤醒这一格的伙伴", Kind.BASIC_ATTACK: "强袭",
}
CHOICE_TITLES = {
    Kind.EVOLVE: "进化：选目标形态与支付方式",
    Kind.LEARN: "学习技能：用哪张学习机教谁；技能槽满了要选替换掉哪个",
    Kind.SPECIALIZE: "专精：选一项",
    Kind.LINK: "建立融合链接：选一组",
    Kind.PLAY_CARD: "这张卡用在哪只单位身上",
    Kind.DISCARD_FOR_ENERGY: "弃牌转换：弃掉哪张牌、给谁 1 EP",
    Kind.DECLARE: "胜利宣言：选一条路线",
    Kind.SKILL: "全图技能：选一个已揭示的目标",
}


def target_of(action: GameAction) -> Optional[int]:
    """这条命令落在哪一格（移动看终点）。"""
    if action.kind == Kind.MOVE:
        return int(action.path[-1]) if action.path else None
    return None if action.target_tile is None else int(action.target_tile)


def describe(option: CommandOption, view: Dict[str, Any]) -> str:
    """确认气泡里的文字：行动、单位、费用、已知信息预览、风险提示。"""
    action = option.action
    kind = action.kind
    if kind == Kind.END:
        left = int(view["you"]["ap"])
        return "结束轮次" if left <= 0 else (
            "结束轮次：本轮你还剩 %d AP。\n结束后本轮不能再行动，剩下的 AP 不保留。" % left)
    if kind == Kind.CHOOSE:
        if action.route == "momentum":
            unit = unit_of(view, (view.get("pending") or {}).get("context", {}).get("unit_id"))
            if list(action.choice_ids) == ["skip"]:
                return "跳过这次免费移动"
            return "战斗惯性：%s 免费移到 %s\n不花 AP、不计疲劳；仍会触发警戒与火焰场地。" % (
                unit["name"] if unit else "击倒者", tile_name(int(action.choice_ids[0])))
    card = _hand_card(view, action.card_instance_id) if kind in CARD_KINDS else None
    title = option_title(option, view)
    tile = target_of(action)
    unit = unit_of(view, action.unit_id)
    if card is not None and unit is not None:
        title = "%s → %s" % (card["name"], unit["name"])              # 用卡：这张牌用在谁身上
    elif tile is not None and kind in TARGET_VERB:
        title = "%s %s" % (TARGET_VERB[kind], tile_name(tile))
    elif tile is not None and kind == Kind.SKILL:
        title = "%s · 目标 %s" % (title, tile_name(tile))
    lines = ["%s · %s" % (title, cost_text(option) + _ap_left(option, view))]
    if card is not None:
        lines.append(_card_line(option, view, card))                  # 这张牌是做什么的（规则书里的说明）
    elif unit is not None and kind not in (Kind.EVOLVE, Kind.LEARN, Kind.SPECIALIZE, Kind.LINK, Kind.DECLARE):
        lines.append("单位：%s" % unit["name"])
    if kind in (Kind.BASIC_ATTACK, Kind.SKILL):
        summary = attack_summary(view, action)
        if summary:
            lines.append(summary)
    note = NOTES.get(kind)
    if note:
        lines.append(note)
    detail = option_detail(option, view)
    if card is None and detail and detail != option_title(option, view):
        lines.append(detail)
    lines.extend(option.cost.notes)
    return "\n".join(lines)


def _hand_card(view: Dict[str, Any], instance: Optional[int]) -> Optional[Dict[str, Any]]:
    return next((card for card in view["you"]["hand"] if card["instance"] == instance), None)


def _card_line(option: CommandOption, view: Dict[str, Any], card: Dict[str, Any]) -> str:
    """用卡 / 学习机 / 弃牌转换：气泡里的第二行。"""
    kind = option.action.kind
    if kind == Kind.DISCARD_FOR_ENERGY:
        return DISCARD_NOTE
    return str(card.get("desc") or "") + (_replaced(view, option.action) if kind == Kind.LEARN else "")


def _replaced(view: Dict[str, Any], action: GameAction) -> str:
    """学习机要替换掉哪个技能（技能槽满了的时候）。"""
    names = []
    for item in action.choice_ids:
        if str(item).startswith(REPLACE_PREFIX):
            skill = skill_of(view, action.unit_id, str(item)[len(REPLACE_PREFIX):])
            names.append(skill["name"] if skill else "")
    return "；替换掉「%s」" % "、".join(name for name in names if name) if names else ""


def _ap_left(option: CommandOption, view: Dict[str, Any]) -> str:
    """花 AP 的行动：写明做完之后本轮还剩多少 AP（免费行动不写）。费用是引擎算好的最终费用，含疲劳。"""
    if int(option.ap) <= 0:
        return ""
    return "，之后剩 %d AP" % max(0, int(view["you"]["ap"]) - int(option.ap))


def pick_line(option: CommandOption, view: Dict[str, Any]) -> str:
    """选择对话框里的一行：做什么（落在哪一格）、走哪条路线、花多少。"""
    action = option.action
    detail = option_detail(option, view)
    tile = target_of(action)
    if tile is not None and action.kind in TARGET_VERB:          # 移动、侦察、探索、强袭……：写明落在哪一格
        detail = "%s %s" % (TARGET_VERB[action.kind], tile_name(tile))
    if action.path:
        detail += "（路线 %s）" % " → ".join(tile_name(int(step)) for step in action.path)
    return "%s · %s" % (detail, cost_text(option))


def enemy_lines(view: Dict[str, Any], tile: int) -> List[str]:
    """这一格上可见的敌方单位：只写投影里有的（选秀公开的定位 / 属性 / 移动类型，揭示后的面板）。"""
    token = view["tiles"][tile]["occupant"]
    record = enemy_record(view, token) if isinstance(token, str) else None
    if record is None:
        return []
    who = record["name"] if record["species_known"] else "身份未知"
    lines = ["敌方单位 %s（令牌 %s）" % (who, record["token"]),
             "选秀公开：%s · %s · %s" % (type_text(record["types"]), ROLE_NAMES.get(record["role"] or "", ""),
                                       MOVEMENT_NAMES.get(record["movement"] or "", ""))]
    stats = record.get("stats")
    if stats:
        lines.append("HP %d/%d · ATK %d · ARM %d · MOV %d" % (
            stats["hp"], stats["max_hp"], stats["atk"], stats["arm"], stats["mov"]))
    if record["skills"]:
        lines.append("已知技能：%s" % "、".join(record["skills"]))
    statuses = [s["kind"] for s in record.get("statuses") or []]
    if statuses:
        lines.append("异常：%s" % "、".join(STATUS_NAMES.get(kind, kind) for kind in statuses))
    return lines


def choice_title(kind: Kind) -> str:
    return CHOICE_TITLES.get(kind, "选择")
