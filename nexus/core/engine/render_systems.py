"""事件渲染规则之三：卡牌与培养、强化与融合、控制与胜利、紧急唤醒。

- 公开：控制（占领 / 失去 / 共鸣积分）、宣言及其取消与完成、链接触发（对手由此得知类型）、紧急唤醒
- 只给拥有者：手牌相关（用卡、弃牌）、培养（进化 / 专精 / 解除辉石 / 学习技能）、
  强化的候选 / 选择 / 发动、额外 AP、待选择的提示
- 进化与辉石装备：对方只在**看得见这只单位**时得知（"可见装备同理"）；身份未知时不给形态名
- 用卡：拥有者看到卡名；对方的天气卡对所有人公开，其余只有目标单位对其可见时才知道"用了道具"
- 链接建立：对方只知道"建立了链接"，类型要到首次触发才公开
"""

from typing import Any, Dict, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState
from .render_util import foe_label, pick, player_name, sees, unit_label

ROUTE_TEXT = {"ace": "王牌觉醒", "resonance": "团队共鸣", "hegemony": "遗迹霸权",
              "suppression": "战场压制", "annihilation": "全灭"}
_SPECIALIZATION_TEXT = {"atk": "攻击 +1", "arm": "防御 +1", "ep": "能量上限 +1"}


def _mine(state: GameState, viewer: int, data: Dict[str, Any]) -> bool:
    """事件是不是"关于观看者自己的"：按事件的归属（玩家，或单位的主人）。"""
    if "player" in data:
        return data["player"] == viewer
    return "unit_id" in data and state.units[data["unit_id"]].owner == viewer


def _own(state: GameState, viewer: int, ev: GameEvent, text: str) -> Optional[ViewerEvent]:
    """只给事件的主人看。"""
    if not _mine(state, viewer, ev.data):
        return None
    return ViewerEvent(ev.kind, text, dict(ev.data), state.revision)


def _public(ev: GameEvent, text: str, state: GameState, shown: Optional[Dict[str, Any]] = None) -> ViewerEvent:
    return ViewerEvent(ev.kind, text, dict(ev.data) if shown is None else shown, state.revision)


def _growth(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """培养：进化、专精、辉石、学习技能。对方只在看得见这只单位时得知进化与装备辉石。"""
    data = ev.data
    kind = ev.kind
    unit_id = data["unit_id"]
    if not _mine(state, viewer, data):
        change = _visible_change(state, registry, viewer, ev)
        return None if change is None else ViewerEvent(kind, change[0], change[1], state.revision)
    if kind == Ev.EVOLVED:                          # 用进化**之前**的名字称呼它
        old = registry.species[data["from_species"]].name
        where = state.units[unit_id].position
        name = "%s（%s）" % (old, tile_name(where)) if where is not None else old
    else:
        name = unit_label(state, registry, viewer, unit_id)
    if kind == Ev.EVOLVED:
        text = "%s 进化成了 %s" % (name, registry.species[data["to"]].name)
        text += "，学会「%s」" % registry.skills[data["new_skill"]].name
        if data.get("replaced"):
            text += "，忘记「%s」" % registry.skills[data["replaced"]].name
    elif kind == Ev.SPECIALIZED:
        text = "%s 完成专精（%s）" % (name, _SPECIALIZATION_TEXT[data["specialization"]])
    elif kind == Ev.EVIOLITE_EQUIPPED:
        text = "%s 装备了进化辉石（最大 HP +%d）" % (name, int(data["amount"]))
    elif kind == Ev.EVIOLITE_REMOVED:
        text = "%s 解除了进化辉石（最大 HP −%d）" % (name, int(data["amount"]))
    elif kind == Ev.SKILL_LEARNED:
        text = "%s 学会了「%s」" % (name, registry.skills[data["skill_id"]].name)
        if data.get("replaced"):
            text += "，忘记「%s」" % registry.skills[data["replaced"]].name
    else:
        text = "%s 忘记了「%s」" % (name, registry.skills[data["skill_id"]].name)
    return ViewerEvent(kind, text, dict(data), state.revision)


def _visible_change(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent):
    """对方看得见这只单位时，它的进化与装备辉石是公开的（"可见装备同理"）。
    身份未知时只说"发生了变化"，不给形态名。返回 (文字, 字段) 或 None。"""
    data = ev.data
    if ev.kind not in (Ev.EVOLVED, Ev.EVIOLITE_EQUIPPED) or not sees(state, viewer, data["unit_id"]):
        return None
    record = state.players[viewer].unit_intel[data["unit_id"]]
    if not record.species_known:
        return "%s 发生了变化" % foe_label(state, registry, viewer, data["unit_id"]), pick(data, "unit_id")
    token = state.players[viewer].token_by_unit.get(data["unit_id"], "")
    if ev.kind == Ev.EVOLVED:
        return ("%s%s 进化成了 %s" % (registry.species[data["from_species"]].name, token,
                                   registry.species[data["to"]].name), pick(data, "unit_id", "to"))
    species = registry.species[state.units[data["unit_id"]].species_id].name
    return "%s%s 装备了进化辉石" % (species, token), pick(data, "unit_id")


def _card(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """用卡与弃牌。"""
    data = ev.data
    kind = ev.kind
    name = registry.cards[data["card"]].name
    if _mine(state, viewer, data):
        if kind == Ev.CARD_DISCARDED:
            text = "弃牌转换：弃掉「%s」" % name
        else:
            text = "使用了「%s」" % name
            if data.get("unit_id") is not None:
                text += " → %s" % unit_label(state, registry, viewer, data["unit_id"])
        return ViewerEvent(kind, text, dict(data), state.revision)
    if kind == Ev.CARD_DISCARDED:
        return None                                      # 手牌内容私有
    if data.get("kind") == "weather":                    # 求雨 / 大晴天：公开
        return _public(ev, "%s 使用了「%s」" % (player_name(ev.actor), name), state,
                       pick(data, "player", "card", "kind"))
    if data.get("unit_id") is not None and sees(state, viewer, data["unit_id"]):
        return _public(ev, "%s 对 %s 使用了道具" % (player_name(ev.actor),
                                                  foe_label(state, registry, viewer, data["unit_id"])), state,
                       pick(data, "player", "unit_id"))
    return None


def _augment(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """强化：候选、选择、发动、裂隙。未触发的效果不对对手公开，对手只知数量。"""
    data = ev.data
    kind = ev.kind
    if kind == Ev.AUGMENT_CHOSEN and not _mine(state, viewer, data):
        return _public(ev, "%s 选定了强化" % player_name(data["player"]), state, pick(data, "player"))
    if not _mine(state, viewer, data):
        return None
    if kind == Ev.AUGMENT_CANDIDATES:
        text = "强化三选一：" + "、".join(c["name"] for c in data["candidates"])
    elif kind == Ev.RIFT_OPENED:
        text = "%s 发现了裂隙！可从中选择强化：%s" % (
            unit_label(state, registry, viewer, data["unit_id"]),
            "、".join(c["name"] for c in data["candidates"]))
    elif kind == Ev.AUGMENT_CHOSEN:
        text = "选择了强化「%s」" % data["name"]
    else:
        text = "强化「%s」发动" % data["name"]
    return ViewerEvent(kind, text, dict(data), state.revision)


def _choice_required(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    if data.get("player") != viewer:
        return None
    text = "%s 可借战斗惯性免费移到相邻一格" % unit_label(state, registry, viewer, data["unit_id"])
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _link(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """链接建立：对方只知"建立了"；链接触发：类型随之公开。"""
    data = ev.data
    owner = state.units[data["unit_a"]].owner
    if ev.kind == Ev.LINK_ESTABLISHED and viewer != owner:
        return _public(ev, "%s 建立了融合链接" % player_name(owner), state, pick(data, "player"))
    if ev.kind == Ev.LINK_ESTABLISHED:
        text = "建立了融合链接「%s」（%s ↔ %s）" % (
            data["name"], unit_label(state, registry, viewer, data["unit_a"]),
            unit_label(state, registry, viewer, data["unit_b"]))
    else:
        whose = "" if viewer == owner else "对方的"
        text = "%s融合链接「%s」发动" % (whose, data["name"])
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _control(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    """控制与宣言：全部公开（宣言及目标对双方公开）。"""
    data = ev.data
    kind = ev.kind
    who = player_name(data["player"])
    where = tile_name(data["tile"]) if "tile" in data else ""
    route = ROUTE_TEXT.get(data.get("route"), data.get("route"))
    if kind == Ev.CLAIM_SET:
        text = "%s 控制了 %s" % (who, where)
    elif kind == Ev.CLAIM_LOST:
        text = "%s 失去了 %s 的控制" % (who, where)
    elif kind == Ev.CLAIM_FAILED:
        text = "%s 的遗迹共鸣失败：%s 处于争议之中" % (who, where)
    elif kind == Ev.CP_GAINED:
        text = "%s 稳定控制 %s，共鸣积分 +1（现有 %d）" % (who, where, int(data["cp"]))
    elif kind == Ev.DECLARATION_MADE:
        text = "%s 宣言「%s」" % (who, route)
        if data.get("target_unit_id") is not None:
            text += "（王牌：%s）" % foe_label(state, registry, viewer, data["target_unit_id"])
    elif kind == Ev.DECLARATION_CANCELLED:
        text = "%s 的「%s」宣言中途失效，被取消" % (who, route)
    else:
        text = "%s 完成了「%s」仪式" % (who, route)
    return ViewerEvent(kind, text, dict(data), state.revision)


def _emergency(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    """紧急唤醒：位置与身份对双方公开。"""
    data = ev.data
    text = "%s 紧急唤醒：%s 出现在 %s" % (player_name(data["player"]),
                                       foe_label(state, registry, viewer, data["unit_id"]),
                                       tile_name(data["tile"]))
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _ap_gained(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    return _own(state, viewer, ev, "共同进退：第 3 只单位行动完毕，AP +1（现有 %d）" % int(data["ap"]))


RULES = {
    Ev.AP_GAINED: _ap_gained,
    Ev.EMERGENCY_AWAKEN: _emergency,
    Ev.EVOLVED: _growth,
    Ev.SPECIALIZED: _growth,
    Ev.EVIOLITE_EQUIPPED: _growth,
    Ev.EVIOLITE_REMOVED: _growth,
    Ev.SKILL_LEARNED: _growth,
    Ev.SKILL_FORGOTTEN: _growth,
    Ev.CARD_PLAYED: _card,
    Ev.CARD_DISCARDED: _card,
    Ev.AUGMENT_CANDIDATES: _augment,
    Ev.AUGMENT_CHOSEN: _augment,
    Ev.AUGMENT_TRIGGERED: _augment,
    Ev.RIFT_OPENED: _augment,
    Ev.CHOICE_REQUIRED: _choice_required,
    Ev.LINK_ESTABLISHED: _link,
    Ev.LINK_TRIGGERED: _link,
    Ev.CLAIM_SET: _control,
    Ev.CLAIM_LOST: _control,
    Ev.CLAIM_FAILED: _control,
    Ev.CP_GAINED: _control,
    Ev.DECLARATION_MADE: _control,
    Ev.DECLARATION_CANCELLED: _control,
    Ev.DECLARATION_COMPLETED: _control,
}
