"""事件渲染：把真值 GameEvent 按观看者过滤成 ViewerEvent（设计 04A §6）。

原始 GameEvent 永不离开 core。每种事件在这里明确决定"行动者看到什么、对方看到什么"，
判断只依据观看者**自己**的档案（可见性、是否已揭示身份）。
另外对比事务前后的可见性，合成"发现 / 失去踪影"事件。
"""

from typing import Any, Dict, List, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState
from ..systems import intel as intel_mod
from .render_combat import RULES as _COMBAT_RULES
from .render_effects import RULES as _EFFECT_RULES
from .render_util import ROLE_TEXT as _ROLE_TEXT
from .render_util import pick
from .render_util import player_name as _player_name
from .render_util import sees as _sees
from .render_util import unit_label

_DIRECTION_TEXT = ("上方", "左边", "右边", "下方")

#: 战斗、状态、环境、成长类事件的渲染规则（各自模块的规则表合并而成）
_DETAIL_RULES = dict(_COMBAT_RULES)
_DETAIL_RULES.update(_EFFECT_RULES)


def _render(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    kind = ev.kind
    data = ev.data
    mine = ev.actor == viewer
    rev = state.revision

    if kind == Ev.ACTION_STARTED:
        text = "%s：%s" % (_player_name(ev.actor), data.get("label", data.get("action", "")))
        return ViewerEvent(kind, text, dict(data), rev)
    if kind in (Ev.PHASE_CHANGED, Ev.ROUND_STARTED, Ev.ROUND_ENDED, Ev.GAME_FINISHED):
        text = {"phase_changed": "阶段切换", "round_started": "第 %d 轮开始" % state.round,
                "round_ended": "第 %d 轮结束" % state.round, "game_finished": "对局结束"}[kind]
        return ViewerEvent(kind, text, dict(data), rev)
    if kind == Ev.MOVED:
        unit_id = data["unit_id"]
        if data.get("destination") is None:
            return None                          # 没有终点（例如途中被击倒）：无可播报
        if state.units[unit_id].owner == viewer:
            return ViewerEvent(kind, "%s 移动到 %s" % (registry.species[state.units[unit_id].species_id].name,
                                                        tile_name(data["destination"])), dict(data), rev)
        if _sees(state, viewer, unit_id):
            shown = dict(data)
            shown.pop("path", None)
            return ViewerEvent(kind, "%s 移动到 %s" % (unit_label(state, registry, viewer, unit_id),
                                                        tile_name(data["destination"])), shown, rev)
        return None
    if kind == Ev.MOVE_STOPPED:
        if state.units[data["unit_id"]].owner != viewer:
            return None
        text = ("目标格已在移动途中清理，无需探索" if data.get("reason") == "explore_target_already_cleared"
                else "移动被打断，探索未能进行")
        return ViewerEvent(kind, text, dict(data), rev)
    if kind == Ev.COLLISION_REVEALED:
        return ViewerEvent(kind, "%s 在 %s 撞见了 %s" % (
            unit_label(state, registry, viewer, data["unit_id"]), tile_name(data["tile"]),
            unit_label(state, registry, viewer, data["blocked_by"])), dict(data), rev)
    if kind == Ev.SCOUTED:
        if not mine:
            return None
        return ViewerEvent(kind, _scout_text(state, registry, viewer, data), dict(data), rev)
    if kind == Ev.EXPLORED:
        return ViewerEvent(kind, _explore_text(state, registry, viewer, ev), dict(data), rev)
    if kind in (Ev.ITEM_GAINED, Ev.FRAGMENT_GAINED, Ev.TRAP_IDENTIFIED, Ev.TRAP_DISARMED, Ev.CARD_DRAWN):
        # 只给当事人看：按事件的归属（抽牌看 player，其余看单位的主人），而不是按事务的行动者
        if "player" in data:
            owner_only = data.get("player") == viewer
        else:
            owner_only = state.units[data["unit_id"]].owner == viewer
        if not owner_only:
            return None
        texts = {
            Ev.ITEM_GAINED: lambda: "获得了道具「%s」" % registry.cards[data["card"]].name,
            Ev.FRAGMENT_GAINED: lambda: "获得了 1 个碎片",
            Ev.TRAP_IDENTIFIED: lambda: "%s 有危险，暂时留在格内" % tile_name(data["tile"]),
            Ev.TRAP_DISARMED: lambda: "安全拆除了 %s 的陷阱" % tile_name(data["tile"]),
            Ev.CARD_DRAWN: lambda: "抽到了「%s」" % registry.cards[data["card"]].name,
        }
        return ViewerEvent(kind, texts[kind](), dict(data), rev)
    if kind == Ev.UNIT_AWAKENED:
        forced = bool(data.get("forced"))
        if state.units[data["unit_id"]].owner != viewer:
            # 自己的攻击打醒了敌方休眠单位：得到真实结果，但只以对方令牌相称
            if forced and mine:
                return ViewerEvent(kind, "%s 被击后惊醒，进入激活状态" % unit_label(
                    state, registry, viewer, data["unit_id"]), pick(data, "unit_id", "tile"), rev)
            return None
        if forced:
            return ViewerEvent(kind, "%s 被攻击后惊醒，自动激活" % unit_label(
                state, registry, viewer, data["unit_id"]), dict(data), rev)
        return ViewerEvent(kind, "%s 苏醒了" % unit_label(state, registry, viewer, data["unit_id"]),
                           dict(data), rev)
    rule = _DETAIL_RULES.get(kind)
    if rule is not None:
        return rule(state, registry, viewer, ev)
    return ViewerEvent(kind, kind, dict(data), rev)


def _scout_text(state: GameState, registry: DataRegistry, viewer: int, data: Dict[str, Any]) -> str:
    if not data.get("changed"):
        return "侦察 %s：没有新的发现" % tile_name(data["tile"])
    clue = data.get("clue")
    text = "侦察 %s：%s" % (tile_name(data["tile"]), intel_mod.CLUE_TEXT.get(clue, "无反应"))
    if data.get("unit_token"):
        text += "；发现敌方单位 %s" % data["unit_token"]
        if data.get("types"):
            text += "（%s·%s）" % ("/".join(data["types"]), _ROLE_TEXT.get(data.get("role"), ""))
        if data.get("species_known"):
            for uid, token in state.players[viewer].token_by_unit.items():
                if token == data["unit_token"]:
                    text += "，身份是 %s" % registry.species[state.units[uid].species_id].name
    kind = data.get("kind")
    if kind and kind not in ("empty",):
        text += "；类别：%s" % {"danger": "危险", "dormant_unit": "宝可梦", "item": "道具",
                              "fragment": "碎片", "rift": "裂隙"}.get(kind, kind)
    if data.get("item"):
        text += "（%s）" % registry.cards[data["item"]].name
    if data.get("trap"):
        text += "（%s）" % {"voltorb": "雷电球", "decoy": "拟态"}[data["trap"]]
    if data.get("own_unit_id"):
        text += "；是己方的 %s" % registry.species[state.units[data["own_unit_id"]].species_id].name
    return text


def _explore_text(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> str:
    data = ev.data
    mine = ev.actor == viewer
    where = tile_name(data["tile"])
    content = data.get("content")
    if mine:
        head = "%s 探索 %s：" % (unit_label(state, registry, viewer, data["unit_id"]), where)
        if content == "empty":
            return head + "空格，已清理"
        if content == "own_dormant":
            return head + "找到了己方伙伴，自动唤醒"
        if content == "enemy_dormant":
            return head + "发现了敌方休眠单位 %s（无伤害）" % unit_label(
                state, registry, viewer, data["target_unit"])
        if content == "item":
            return head + ("手牌已满，道具留在格内" if data.get("kept") else "取得了道具")
        if content == "fragment":
            return head + "取得了成长碎片"
        if content == "trap_disarmed":
            return head + "拆除了陷阱"
        return head + "有危险，暂时留在格内"
    if content == "enemy_dormant" and state.units[data["target_unit"]].owner == viewer:
        direction = data.get("direction")
        where_from = _DIRECTION_TEXT[direction] if direction is not None else "相邻方向"
        scout = state.units[data["unit_id"]]
        brief = registry.species[scout.base_species_id]
        return "%s 在 %s 被探测：对方单位在其%s（%s·%s）" % (
            unit_label(state, registry, viewer, data["target_unit"]), where, where_from,
            "/".join(t.name for t in brief.types), _ROLE_TEXT.get(brief.role.name.lower(), ""))
    if data.get("cleared"):
        return "%s 已被清理" % where
    return ""


def _sightings(state: GameState, registry: DataRegistry, viewer: int, before: Dict[int, bool],
               seen_now: bool) -> List[ViewerEvent]:
    """对比事务前后的可见性，合成"发现 / 失去踪影"事件。``seen_now`` 选择其中一种。"""
    out = []  # type: List[ViewerEvent]
    player = state.players[viewer]
    for unit_id in sorted(player.unit_intel):
        record = player.unit_intel[unit_id]
        was = before.get(unit_id, False)
        now = record.current_visible
        if seen_now and now and not was and record.last_position is not None:
            out.append(ViewerEvent("unit_seen", "发现 %s 出现在 %s" % (
                unit_label(state, registry, viewer, unit_id), tile_name(record.last_position)),
                {"unit_token": player.token_by_unit.get(unit_id), "position": record.last_position},
                state.revision))
        elif not seen_now and was and not now and record.last_position is not None:
            out.append(ViewerEvent("unit_lost", "%s 在 %s 处失去踪影" % (
                unit_label(state, registry, viewer, unit_id), tile_name(record.last_position)),
                {"unit_token": player.token_by_unit.get(unit_id), "last_position": record.last_position},
                state.revision))
    return out


def render_events(state: GameState, registry: DataRegistry, viewer: int,
                  before: List[Dict[int, bool]], events: List[GameEvent]) -> List[ViewerEvent]:
    """把一组真值事件渲染成某个观看者的 ViewerEvent 列表。

    "发现"排在最前（后面的事件会以它的令牌相称），"失去踪影"排在最后。
    """
    out = []  # type: List[ViewerEvent]
    for ev in events:
        rendered = _render(state, registry, viewer, ev)
        if rendered is not None and rendered.text != "":
            out.append(rendered)
    return _sightings(state, registry, viewer, before[viewer], True) + out + \
        _sightings(state, registry, viewer, before[viewer], False)
