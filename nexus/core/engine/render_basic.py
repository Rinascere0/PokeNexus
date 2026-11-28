"""事件渲染规则之零：流程、费用、移动、侦察与探索、只给当事人的拾取。

这里只决定"给不给看、给看多少"，文字尽量简短：
- 流程（阶段、轮次、对局结果）与碰撞：公开
- 侦察结果、拾取（道具 / 碎片 / 陷阱）、被打断的移动：只给当事人
- 移动：主人看完整路径；对方只在看得见这只单位时知道它到了哪一格，不知道路径
- 探索：探索者看到发现了什么；别人只知道"哪一格被清理了"，以及"自己的休眠伙伴被谁探测到"
"""

from typing import Any, Dict, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import Ev, GameEvent, ViewerEvent
from ..model_game import GameState
from ..systems import intel as intel_mod
from .render_util import ROLE_TEXT, player_name, sees, unit_label
from .render_systems import ROUTE_TEXT

_DIRECTION_TEXT = ("上方", "左边", "右边", "下方")
_FLOW_TEXT = {"phase_changed": "阶段切换", "round_started": "第 %d 轮开始", "round_ended": "第 %d 轮结束"}
_CONTENT_TEXT = {"empty": "是空格，已清理", "own_dormant": "找到了己方伙伴，自动唤醒",
                 "enemy_dormant": "发现了敌方休眠单位 %s（无伤害）", "fragment": "取得了成长碎片",
                 "rift": "发现了裂隙", "trap": "有危险，暂时留在格内", "trap_disarmed": "拆除了陷阱"}


def _action_started(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    text = "%s：%s" % (player_name(ev.actor), data.get("label", data.get("action", "")))
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _flow(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    if ev.kind == Ev.GAME_FINISHED:
        winner = data.get("winner")
        head = "对局结束：平局" if winner is None else "对局结束：%s获胜" % player_name(winner)
        reason = str(data.get("reason") or "")
        if reason == "ANNIHILATION" or reason == "MUTUAL_ANNIHILATION":
            tail = "（全灭）"
        elif reason.startswith("RITUAL"):
            tail = "（完成%s仪式）" % ROUTE_TEXT.get(str(data.get("route")), "胜利")
        else:
            tail = "（第 12 轮终局评分）"
    elif "round" in data:
        head, tail = _FLOW_TEXT[ev.kind] % int(data["round"]), ""
    else:
        head, tail = _FLOW_TEXT[ev.kind], ""
    return ViewerEvent(ev.kind, head + tail, dict(data), state.revision)


def _moved(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    unit_id = data["unit_id"]
    if data.get("destination") is None:
        return None                          # 没有终点（例如途中被击倒）：无可播报
    if state.units[unit_id].owner == viewer:
        lead = "战斗惯性：" if data.get("reason") == "battle_momentum" else ""
        return ViewerEvent(ev.kind, "%s%s 移动到 %s" % (lead, unit_label(state, registry, viewer, unit_id),
                                                     tile_name(data["destination"])), dict(data), state.revision)
    if sees(state, viewer, unit_id):
        shown = dict(data)
        shown.pop("path", None)              # 敌方移动路径不公开
        return ViewerEvent(ev.kind, "%s 移动到 %s" % (unit_label(state, registry, viewer, unit_id),
                                                     tile_name(data["destination"])), shown, state.revision)
    return None


def _move_stopped(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    if state.units[data["unit_id"]].owner != viewer:
        return None
    text = ("目标格已在移动途中清理，无需探索" if data.get("reason") == "explore_target_already_cleared"
            else "移动被打断，探索未能进行")
    return ViewerEvent(ev.kind, text, dict(data), state.revision)


def _collision(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    return ViewerEvent(ev.kind, "%s 在 %s 撞见了 %s" % (
        unit_label(state, registry, viewer, data["unit_id"]), tile_name(data["tile"]),
        unit_label(state, registry, viewer, data["blocked_by"])), dict(data), state.revision)


def _scouted(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    if ev.actor != viewer:
        return None                          # 私人侦察结果不公开
    return ViewerEvent(ev.kind, scout_text(state, registry, viewer, ev.data), dict(ev.data), state.revision)


def scout_text(state: GameState, registry: DataRegistry, viewer: int, data: Dict[str, Any]) -> str:
    if not data.get("changed"):
        return "侦察 %s：没有新的发现" % tile_name(data["tile"])
    clue = data.get("clue")
    text = "侦察 %s：%s" % (tile_name(data["tile"]), intel_mod.CLUE_TEXT.get(clue, "无反应"))
    if data.get("unit_token"):
        text += "；发现敌方单位 %s" % data["unit_token"]
        if data.get("types"):
            text += "（%s·%s）" % ("/".join(data["types"]), ROLE_TEXT.get(data.get("role"), ""))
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


def _private_gain(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    """只给当事人看：拾取、陷阱、抽到的牌（按事件的归属，而不是按事务的行动者）。"""
    data = ev.data
    if "player" in data:
        owner_only = data["player"] == viewer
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
    return ViewerEvent(ev.kind, texts[ev.kind](), dict(data), state.revision)


def _explored(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> ViewerEvent:
    data = ev.data
    mine = ev.actor == viewer
    where = tile_name(data["tile"])
    content = data.get("content")
    if mine:
        head = "%s 探索 %s：" % (unit_label(state, registry, viewer, data["unit_id"]), where)
        if content == "enemy_dormant":
            return ViewerEvent(ev.kind, head + _CONTENT_TEXT[content] % unit_label(
                state, registry, viewer, data["target_unit"]), dict(data), state.revision)
        if content == "item":
            return ViewerEvent(ev.kind, head + ("手牌已满，道具留在格内" if data.get("kept") else "取得了道具"),
                               dict(data), state.revision)
        return ViewerEvent(ev.kind, head + _CONTENT_TEXT.get(content, content), dict(data), state.revision)
    if content == "enemy_dormant" and state.units[data["target_unit"]].owner == viewer:
        direction = data.get("direction")
        where_from = _DIRECTION_TEXT[direction] if direction is not None else "相邻方向"
        brief = registry.species[state.units[data["unit_id"]].base_species_id]
        return ViewerEvent(ev.kind, "%s 在 %s 被探测：对方单位在其%s（%s·%s）" % (
            unit_label(state, registry, viewer, data["target_unit"]), where, where_from,
            "/".join(t.name for t in brief.types), ROLE_TEXT.get(brief.role.name.lower(), "")),
            dict(data), state.revision)
    if data.get("cleared"):                              # 别人只知道哪一格被清理了，不知道原来有什么
        return ViewerEvent(ev.kind, "%s 已被清理" % where, {"tile": data["tile"], "cleared": True},
                           state.revision)
    return ViewerEvent(ev.kind, "", {}, state.revision)


def _awakened(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    data = ev.data
    forced = bool(data.get("forced"))
    if state.units[data["unit_id"]].owner != viewer:
        # 自己的攻击打醒了敌方休眠单位：得到真实结果，但只以对方令牌相称
        if forced and ev.actor == viewer:
            return ViewerEvent(ev.kind, "%s 被击后惊醒，进入激活状态" % unit_label(
                state, registry, viewer, data["unit_id"]),
                {k: data[k] for k in ("unit_id", "tile") if k in data}, state.revision)
        return None
    lead = "被攻击后惊醒，自动激活" if forced else "苏醒了"
    return ViewerEvent(ev.kind, "%s %s" % (unit_label(state, registry, viewer, data["unit_id"]), lead),
                       dict(data), state.revision)


RULES = {
    Ev.ACTION_STARTED: _action_started,
    Ev.PHASE_CHANGED: _flow,
    Ev.ROUND_STARTED: _flow,
    Ev.ROUND_ENDED: _flow,
    Ev.GAME_FINISHED: _flow,
    Ev.MOVED: _moved,
    Ev.MOVE_STOPPED: _move_stopped,
    Ev.COLLISION_REVEALED: _collision,
    Ev.SCOUTED: _scouted,
    Ev.EXPLORED: _explored,
    Ev.ITEM_GAINED: _private_gain,
    Ev.FRAGMENT_GAINED: _private_gain,
    Ev.TRAP_IDENTIFIED: _private_gain,
    Ev.TRAP_DISARMED: _private_gain,
    Ev.CARD_DRAWN: _private_gain,
    Ev.UNIT_AWAKENED: _awakened,
}
