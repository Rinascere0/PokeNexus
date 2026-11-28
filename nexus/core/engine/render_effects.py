"""战斗事件的渲染规则之二：异常、护盾、回复、环境、反应、延迟技能、成长奖励。

- 异常：主人看完整；对方只在单位可见时看到"陷入了什么"，不知道来源
- 护盾、回复、EP、成长奖励：只给单位的主人
- 天气与局部场地：公开（格上的场地本来就在每个人的投影里）
- 反击 / 拦截 / 警戒：相关单位的主人看完整，其余不看
"""

from typing import Any, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState
from .render_util import foe_label, owes, pick, sees, unit_label

STATUS_TEXT = {"burn": "灼烧", "poison": "中毒", "electrified": "感电", "bind": "束缚", "freeze": "冰冻",
               "sleep": "睡眠", "taunt": "挑衅", "weaken": "虚弱", "mark": "标记", "leech": "寄生",
               "protect": "守住"}
_FIELD_TEXT = {"fire": "燃起了火焰", "wet": "变得潮湿", "grass": "长出了草场",
               "smoke": "被烟雾笼罩", "ice": "结了一层冰"}
_FIELD_NOUN = {"fire": "火焰", "wet": "潮湿", "grass": "草场", "smoke": "烟雾", "ice": "冰面"}
_WEATHER_TEXT = {"none": "天气恢复了正常", "rain": "开始下雨了", "sun": "阳光变得强烈"}
_SOURCE_TEXT = {"partner": "找到伙伴", "resource": "获得资源", "ko": "击倒", "relic": "遗迹共鸣",
                "heal": "治疗累计", "intercept": "拦截累计", "final_resonance": "最终共鸣", "link": "融合链接"}
_HEAL_CAUSE = {"grass_field": "草场", "leech": "寄生吸取", "skill": "技能", "card": "道具",
               "last_stand": "背水一战", "link": "精神网络"}
_RP_KIND = {"battle": "战斗", "explore": "探索", "growth": "成长", "control": "控制", "support": "支援"}


def _mine(state: GameState, viewer: int, unit_id: Any) -> bool:
    return unit_id is not None and state.units[unit_id].owner == viewer


def _status_applied(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    unit_id = data["unit_id"]
    status = STATUS_TEXT.get(data["status"], data["status"])
    if _mine(state, viewer, unit_id):
        text = "%s 陷入%s" % (unit_label(state, registry, viewer, unit_id), status)
        source = data.get("source_unit_id")
        if source is not None and not _mine(state, viewer, source):
            text += "（来自 %s）" % foe_label(state, registry, viewer, source)
        return ViewerEvent(ev.kind, text, dict(data), state.revision)
    if not sees(state, viewer, unit_id):
        return None
    text = "%s 陷入%s" % (foe_label(state, registry, viewer, unit_id), status)
    return ViewerEvent(ev.kind, text, pick(data, "unit_id", "status"), state.revision)


def _status_expired(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    unit_id = data["unit_id"]
    if not _mine(state, viewer, unit_id):
        return None
    name = unit_label(state, registry, viewer, unit_id)
    status = STATUS_TEXT.get(data["status"], data["status"])
    reason = data.get("reason")
    if reason == "damage":
        text = "%s 被疼痛惊醒，睡眠解除" % name
    elif reason == "consumed":
        text = "%s 的%s被消耗了" % (name, status)
    else:
        text = "%s 的%s解除了" % (name, status)
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _own_events(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """只给单位主人看的事件：护盾、回复、EP、移动加成、XP、RP。"""
    data = ev.data
    unit_id = data["unit_id"]
    if not _mine(state, viewer, unit_id):
        return None
    name = unit_label(state, registry, viewer, unit_id)
    amount = int(data["amount"])
    kind = ev.kind
    if kind == Ev.SHIELD_GAINED:
        text = "%s 获得了 %d 点护盾（现有 %d）" % (name, amount, int(data["shield"]))
    elif kind == Ev.HP_CHANGED:
        text = "%s 回复了 %d HP" % (name, amount)
        if data.get("cause") in _HEAL_CAUSE:
            text += "（%s）" % _HEAL_CAUSE[data["cause"]]
    elif kind == Ev.MOVE_BONUS:
        text = "%s 本轮剩余的移动 +%d" % (name, amount)
    elif kind == Ev.XP_GAINED:
        text = "%s 获得 %d XP（%s）" % (name, amount, _SOURCE_TEXT.get(data.get("source"), data.get("source")))
    elif kind == Ev.RP_GAINED:
        text = "%s 获得 %d RP（%s）" % (name, amount, _RP_KIND.get(data.get("kind"), data.get("kind")))
    else:
        text = "%s 恢复了 %d EP" % (name, amount)
    return ViewerEvent(kind, text, dict(data), state.revision)


def _weather(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    text = _WEATHER_TEXT.get(data["weather"], "天气变成了 %s" % data["weather"])
    if int(data["remaining"]) > 0:
        text += "（持续 %d 轮）" % int(data["remaining"])
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _field(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    where = tile_name(data["tile"])
    kind = data["field"]
    if ev.kind == Ev.FIELD_CREATED:
        text = "%s %s" % (where, _FIELD_TEXT.get(kind, kind))
        shown = pick(data, "tile", "field", "owner", "remaining")
        if _mine(state, viewer, data.get("source_unit_id")):
            shown["source_unit_id"] = data["source_unit_id"]
        return ViewerEvent(ev.kind, text, shown, state.revision)
    text = "%s 的%s消失了" % (where, _FIELD_NOUN.get(kind, kind))
    return ViewerEvent(ev.kind, text, pick(data, "tile", "field"), state.revision)


def _reaction(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """反击 / 拦截 / 警戒：相关单位的主人看完整。"""
    data = ev.data
    kind = ev.kind
    if kind == Ev.COUNTER_ATTACKED:
        actor, subject = data["unit_id"], data["target"]
        own_text, other_text = "反击 %s", "受到 %s 的反击"
    elif kind == Ev.VIGILANCE_TRIGGERED:
        actor, subject = data["unit_id"], data["target"]
        own_text, other_text = "的警戒被触发，反击 %s", "进入 %s 的警戒范围，遭到反击"
    else:                                            # 拦截：actor 是替挨打的一方
        actor, subject = data["interceptor"], data["original"]
        own_text, other_text = "拦截了攻击，替 %s 承受", "受到的攻击被 %s 拦截"
    if _mine(state, viewer, actor):
        other = foe_label(state, registry, viewer, subject) if subject is not None else "?"
        text = unit_label(state, registry, viewer, actor) + " " + own_text % other
    elif subject is not None and _mine(state, viewer, subject):
        text = unit_label(state, registry, viewer, subject) + " " + other_text % foe_label(
            state, registry, viewer, actor)
    else:
        return None
    return ViewerEvent(kind, text, dict(data), state.revision)


def _chain(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    if not owes(state, viewer, data["source_unit"], data["target"]):
        return None
    text = "电流从 %s 传导到 %s" % (unit_label(state, registry, viewer, data["source_unit"]),
                                  unit_label(state, registry, viewer, data["target"]))
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _delayed(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """预知未来：施法者与目标的主人双方都知道（目标离开原格才能躲开，必须让它的主人知道）。"""
    data = ev.data
    if not owes(state, viewer, data["caster"], data["target"]):
        return None
    skill = registry.skills[data["skill_id"]].name
    caster = unit_label(state, registry, viewer, data["caster"])
    target = unit_label(state, registry, viewer, data["target"])
    if ev.kind == Ev.DELAYED_CAST:
        text = "%s 被 %s 的「%s」锁定，第 %d 轮开始时结算" % (target, caster, skill, int(data["due_round"]))
    elif ev.kind == Ev.DELAYED_RESOLVED:
        text = "「%s」命中了 %s" % (skill, target)
    else:
        text = "「%s」落空：%s 已不在 %s" % (skill, target, tile_name(data["tile"]))
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


RULES = {
    Ev.STATUS_APPLIED: _status_applied,
    Ev.STATUS_EXPIRED: _status_expired,
    Ev.SHIELD_GAINED: _own_events,
    Ev.HP_CHANGED: _own_events,
    Ev.EP_RESTORED: _own_events,
    Ev.MOVE_BONUS: _own_events,
    Ev.XP_GAINED: _own_events,
    Ev.RP_GAINED: _own_events,
    Ev.WEATHER_CHANGED: _weather,
    Ev.FIELD_CREATED: _field,
    Ev.FIELD_EXPIRED: _field,
    Ev.COUNTER_ATTACKED: _reaction,
    Ev.INTERCEPTED: _reaction,
    Ev.VIGILANCE_TRIGGERED: _reaction,
    Ev.CHAIN_CONDUCTED: _chain,
    Ev.DELAYED_CAST: _delayed,
    Ev.DELAYED_RESOLVED: _delayed,
    Ev.DELAYED_MISSED: _delayed,
}
