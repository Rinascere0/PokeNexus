"""事件渲染：把真值 GameEvent 按观看者过滤成 ViewerEvent（设计 04A §6）。

原始 GameEvent 永不离开 core。每种事件都在这里明确决定"行动者看到什么、对方看到什么"，
判断只依据观看者**自己**的档案（可见性、是否已揭示身份）。
规则按主题分在四个模块里，``RULES`` 是它们的合并；``tests`` 断言每一个事件类型都有规则——
没有规则的事件不能带着原始字段直接发出去（那会泄露真值），所以默认分支只给事件类型名。

另外对比事务前后的可见性，合成"发现 / 失去踪影"事件。
"""

from typing import Callable, Dict, List, Optional

from ..constants import tile_name
from ..data.registry import DataRegistry
from ..events import GameEvent, ViewerEvent
from ..model_game import GameState
from .render_basic import RULES as _BASIC_RULES
from .render_combat import RULES as _COMBAT_RULES
from .render_effects import RULES as _EFFECT_RULES
from .render_systems import RULES as _SYSTEM_RULES
from .render_util import unit_label

RULES = {}  # type: Dict[str, Callable]
for _part in (_BASIC_RULES, _COMBAT_RULES, _EFFECT_RULES, _SYSTEM_RULES):
    RULES.update(_part)


def _render(state: GameState, registry: DataRegistry, viewer: int, ev: GameEvent) -> Optional[ViewerEvent]:
    rule = RULES.get(ev.kind)
    if rule is None:                        # 没有规则的事件：只给类型名，绝不带原始字段
        return ViewerEvent(ev.kind, ev.kind, {}, state.revision)
    return rule(state, registry, viewer, ev)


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
