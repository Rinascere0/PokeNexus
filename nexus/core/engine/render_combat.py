"""战斗事件的渲染规则之一：攻击、伤害、击倒、推动、格内容、陷阱（设计 04A §5–§6）。

每条规则只依据观看者**自己**的档案与事件的归属来决定给不给看、给看多少：
- 受击单位的主人：总是知道自己单位的 HP 变化与来源
- 攻击的主人：得到自己攻击的真实结果
- 其他人：只在受击单位对其可见时看到"受了多少伤"，不知道来源；陷阱身份一律不给
"""

from typing import Any, Dict, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState
from .render_util import foe_label, pick, sees, unit_label

_FIXED_CAUSE = {"voltorb": "触发了雷电球", "fire_field": "被火焰灼伤", "burn": "灼烧发作",
                "poison": "毒素发作", "leech": "被寄生吸取", "conduction": "被电流传导"}
_CONTENT_TEXT = {"empty": "是空格，已清理", "item": "的道具被破坏了，格已清理",
                 "fragment": "的成长碎片被破坏了，格已清理", "trap": "的陷阱已移除，格已清理",
                 "rift": "是裂隙，不能被破坏"}


def _attack_launched(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    caster = data["unit_id"]
    name = data["name"]
    if state.units[caster].owner == viewer:
        label = unit_label(state, registry, viewer, caster)
        if data["skill_id"] is None:
            text = "%s 发动强袭 → %s" % (label, tile_name(data["tiles"][0]))
        else:
            covered = "、".join(tile_name(t) for t in data["tiles"])
            text = "%s 使用「%s」（覆盖 %s）" % (label, name, covered)
        return ViewerEvent(ev.kind, text, dict(data), state.revision)
    # 对方：施法者在视野内，或者自己的单位被这一击命中（施法者对其暴露）才知道
    if not (sees(state, viewer, caster) or viewer in data.get("exposed_to", ())):
        return None
    where = tile_name(data["origin"])
    if data["skill_id"] is None:
        text = "%s 从 %s 方向发动了强袭" % (foe_label(state, registry, viewer, caster), where)
    else:
        text = "%s 在 %s 使用了「%s」" % (foe_label(state, registry, viewer, caster), where, name)
    shown = pick(data, "unit_id", "name", "skill_id", "origin", "element")
    return ViewerEvent(ev.kind, text, shown, state.revision)


def _owner_text(state: GameState, registry: DataRegistry, viewer: int, data: Dict[str, Any],
                amount: int, absorbed: int) -> str:
    """受击单位的主人看到的那一句。"""
    target = data["target"]
    name = unit_label(state, registry, viewer, target)
    if data.get("friendly"):
        return "%s 是己方的休眠伙伴，没有受伤" % tile_name(state.units[target].position)  # type: ignore[arg-type]
    source = data.get("source")
    attacker = foe_label(state, registry, viewer, source) if source is not None else "环境"
    cause = data.get("cause") or ""
    if amount > 0:
        if cause in _FIXED_CAUSE:
            head = "%s，%s 受到 %d 点伤害" % (_FIXED_CAUSE[cause], name, amount)
        elif cause == "counter":
            head = "%s 受到 %s 的反击，损失 %d HP" % (name, attacker, amount)
        elif cause == "vigilance":
            head = "%s 进入 %s 的警戒范围，受到 %d 点伤害" % (name, attacker, amount)
        elif data.get("skill_id"):
            head = "%s 被 %s 的「%s」击中，损失 %d HP" % (name, attacker, data["name"], amount)
        else:
            head = "%s 受到 %s 的攻击，损失 %d HP" % (name, attacker, amount)
        return head + ("（护盾吸收了 %d）" % absorbed if absorbed else "")
    if data.get("immune"):
        return "%s 免疫了这次攻击，没有受伤" % name
    if data.get("guarded"):
        return "%s 的守住挡下了这次攻击" % name
    if absorbed:
        return "%s 的护盾吸收了全部 %d 点伤害" % (name, absorbed)
    return "%s 没有受到伤害" % name


def _attacker_text(state: GameState, registry: DataRegistry, viewer: int, data: Dict[str, Any],
                   amount: int, absorbed: int) -> str:
    """攻击的主人看到的那一句：自己攻击的真实结果。"""
    target = foe_label(state, registry, viewer, data["target"])
    if amount > 0:
        text = "对 %s 造成 %d 点伤害" % (target, amount)
        return text + ("（护盾吸收了 %d）" % absorbed if absorbed else "")
    if data.get("immune"):
        return "%s 免疫了这次攻击" % target
    if data.get("guarded"):
        return "%s 的守住挡下了这次攻击" % target
    if absorbed:
        return "%s 的护盾吸收了全部伤害" % target
    return "没有对 %s 造成伤害" % target


def _damage(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    target = data["target"]
    source = data.get("source")
    amount = int(data["amount"])
    absorbed = int(data["absorbed"])
    if state.units[target].owner == viewer:
        return ViewerEvent(ev.kind, _owner_text(state, registry, viewer, data, amount, absorbed),
                           dict(data), state.revision)
    if source is not None and state.units[source].owner == viewer:
        return ViewerEvent(ev.kind, _attacker_text(state, registry, viewer, data, amount, absorbed),
                           dict(data), state.revision)
    if amount <= 0 or not sees(state, viewer, target):
        return None                                   # 看不见的单位受了多少伤、为什么，一概不知
    text = "%s 受到了 %d 点伤害" % (foe_label(state, registry, viewer, target), amount)
    return ViewerEvent(ev.kind, text, pick(data, "target", "amount"), state.revision)


def _knocked_out(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    victim = data["unit_id"]
    killer = data.get("killer_unit_id")
    name = registry.species[state.units[victim].species_id].name    # 击倒是公开事件：身份随之公开
    shown = pick(data, "unit_id", "killer_unit_id")                  # 死因可能暴露陷阱身份，不给对方
    if killer is not None and state.units[killer].owner == viewer:
        text = "%s 击倒了 %s" % (unit_label(state, registry, viewer, killer), name)
    elif killer is not None:
        text = "%s 被 %s 击倒了" % (name, foe_label(state, registry, viewer, killer))
    else:
        text = "%s 倒下了" % name
    return ViewerEvent(ev.kind, text, shown, state.revision)


def _pushed(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    unit_id = data["unit_id"]
    if state.units[unit_id].owner != viewer and not sees(state, viewer, unit_id):
        return None
    text = "%s 被推到 %s" % (unit_label(state, registry, viewer, unit_id), tile_name(data["destination"]))
    return ViewerEvent(ev.kind, text, pick(data, "unit_id", "destination"), state.revision)


def _tile_cleared(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    where = tile_name(data["tile"])
    if ev.actor == viewer:
        return ViewerEvent(ev.kind, "%s %s" % (where, _CONTENT_TEXT.get(data["content"], data["content"])),
                           dict(data), state.revision)
    if not data.get("cleared"):                       # 清理状态本身公开；裂隙只有攻击者知道
        return None
    return ViewerEvent(ev.kind, "%s 已被清理" % where, pick(data, "tile", "cleared"), state.revision)


def _trap_triggered(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    if state.units[data["unit_id"]].owner != viewer:  # 陷阱身份只给踩到的人
        return None
    text = "触发了雷电球陷阱！" if data["trap"] == "voltorb" else "那只是拟态，消散了"
    return ViewerEvent(ev.kind, "%s %s" % (tile_name(data["tile"]), text), dict(data), state.revision)


RULES = {
    Ev.ATTACK_LAUNCHED: _attack_launched,
    Ev.DAMAGE: _damage,
    Ev.UNIT_KNOCKED_OUT: _knocked_out,
    Ev.PUSHED: _pushed,
    Ev.TILE_CLEARED: _tile_cleared,
    Ev.TRAP_TRIGGERED: _trap_triggered,
}
