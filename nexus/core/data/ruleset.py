"""规则集：全部可调数值（ruleset.json）。

内部保存原始字典，对外暴露类型化属性。缺键在加载时即抛 ``DataError``。
"""

from typing import Any, Dict, Tuple

from ..enums import ActionKind, StatusKind


class DataError(Exception):
    """数据文件不合法。"""


def _path(path: str, cast: Any = int) -> property:
    """由点路径生成只读属性。"""
    return property(lambda self: cast(self.get(path)))


class Ruleset(object):
    __slots__ = ("_raw",)

    #: 允许为负的数值路径（其余全部必须非负）
    NEGATIVE_OK = ("counter.power",)

    #: 加载时必须存在的键（点路径）
    REQUIRED = (
        "ruleset_version", "board_size", "players", "team_size", "open_draft_slots",
        "draft_order", "max_rounds", "ap_schedule", "max_extra_ap_per_round",
        "ep.initial", "ep.max", "ep.round_recovery", "ep.charge_amount", "ep.discard_convert_amount",
        "fatigue.free_actions_per_round", "fatigue.extra_ap",
        "damage_action_limit_per_round", "max_free_actions_per_round",
        "hand.limit", "hand.initial_draw", "hand.round_draw", "event_cap", "shield_cap",
        "costs", "growth", "rewards", "vision_range", "scout_range", "search_range",
        "relic_tiles", "central_relic_tile", "core_tiles",
        "deploy.home_rows", "deploy.regional_rows", "deploy.central_rows",
        "deploy.ambush_max_distance", "deploy.regional_near_distance",
        "deploy.resource_near_distance", "deploy.layout_retries",
        "map.items_per_side", "map.fragments_per_side", "map.traps_per_side",
        "map.voltorb_total", "map.decoy_total", "map.rifts_per_side",
        "map.side_items_fixed", "map.side_items_pool",
        "augment_rounds", "augment_tiers", "augment_candidates",
        "link.start_round", "link.range", "link.max_triggers_per_round",
        "declare.min_round", "declare.max_round", "victory", "vp", "status",
        "weather.duration", "field.duration", "field.smoke",
        "counter.power", "counter.ep", "intercept.ep", "intercept.min_arm", "vigilance.ep",
        "voltorb_damage", "fire_field_damage", "conduction_damage", "grass_field_heal",
        "status_tick_damage", "ai.max_commands_per_round",
    )

    def __init__(self, raw: Dict[str, Any]) -> None:
        object.__setattr__(self, "_raw", raw)

    # ------------------------------------------------------------------ 取值
    def get(self, path: str) -> Any:
        node = self._raw  # type: Any
        for key in path.split("."):
            if not isinstance(node, dict) or key not in node:
                raise DataError("ruleset.json 缺少键 %r" % (path,))
            node = node[key]
        return node

    # ------------------------------------------------------------------ 标量
    version = _path("ruleset_version", str)
    board_size = _path("board_size")
    players = _path("players")
    team_size = _path("team_size")
    open_draft_slots = _path("open_draft_slots")
    max_rounds = _path("max_rounds")
    max_extra_ap = _path("max_extra_ap_per_round")
    ep_initial = _path("ep.initial")
    ep_max = _path("ep.max")
    ep_recovery = _path("ep.round_recovery")
    ep_charge = _path("ep.charge_amount")
    ep_discard_convert = _path("ep.discard_convert_amount")
    fatigue_free = _path("fatigue.free_actions_per_round")
    fatigue_extra = _path("fatigue.extra_ap")
    damage_action_limit = _path("damage_action_limit_per_round")
    max_free_actions = _path("max_free_actions_per_round")
    hand_limit = _path("hand.limit")
    hand_initial = _path("hand.initial_draw")
    hand_round_draw = _path("hand.round_draw")
    event_cap = _path("event_cap")
    shield_cap = _path("shield_cap")
    vision_range = _path("vision_range")
    scout_range = _path("scout_range")
    search_range = _path("search_range")
    central_relic_tile = _path("central_relic_tile")
    augment_candidates = _path("augment_candidates")
    link_start_round = _path("link.start_round")
    link_range = _path("link.range")
    link_max_triggers = _path("link.max_triggers_per_round")
    declare_min_round = _path("declare.min_round")
    declare_max_round = _path("declare.max_round")
    weather_duration = _path("weather.duration")
    field_duration = _path("field.duration")
    counter_power = _path("counter.power")
    counter_ep = _path("counter.ep")
    intercept_ep = _path("intercept.ep")
    intercept_min_arm = _path("intercept.min_arm")
    vigilance_ep = _path("vigilance.ep")
    voltorb_damage = _path("voltorb_damage")
    fire_field_damage = _path("fire_field_damage")
    conduction_damage = _path("conduction_damage")
    grass_field_heal = _path("grass_field_heal")
    status_tick_damage = _path("status_tick_damage")
    ai_max_commands = _path("ai.max_commands_per_round")

    # ------------------------------------------------------------------ 复合值
    draft_order = _path("draft_order", tuple)
    ap_schedule = _path("ap_schedule", tuple)
    relic_tiles = _path("relic_tiles", tuple)
    core_tiles = _path("core_tiles", tuple)
    costs = _path("costs", dict)
    growth = _path("growth", dict)
    rewards = _path("rewards", dict)
    deploy = _path("deploy", dict)
    map_rules = _path("map", dict)
    augment_rounds = _path("augment_rounds", tuple)
    augment_tiers = _path("augment_tiers", tuple)
    victory = _path("victory", dict)
    vp = _path("vp", dict)
    status = _path("status", dict)

    @property
    def field_smoke(self) -> Any:
        return self.get("field.smoke")

    # ------------------------------------------------------------------ 派生
    def ap_of(self, round_no: int) -> int:
        """某轮的 AP 预算（轮次从 1 起，按 from_round 取最后一档）。"""
        ap = int(self.ap_schedule[0]["ap"])
        for entry in self.ap_schedule:
            if round_no >= int(entry["from_round"]):
                ap = int(entry["ap"])
        return ap

    def cost(self, kind: ActionKind) -> int:
        """某类行动的基础 AP。"""
        return int(self.costs[kind.name.lower()])

    def has_cost(self, kind: ActionKind) -> bool:
        return kind.name.lower() in self.costs

    def status_duration(self, kind: StatusKind) -> int:
        """某异常状态的持续轮末次数。"""
        return int(self.status[kind.name.lower()])

    def field_duration_for(self, kind_name: str) -> Any:
        """局部场地持续时间：烟雾取 field.smoke，其余取 field.duration。"""
        return self.field_smoke if kind_name == "smoke" else self.field_duration

    def home_rows(self, player: int) -> Tuple[int, ...]:
        return tuple(int(r) for r in self.deploy["home_rows"][str(player)])

    def regional_rows(self, player: int) -> Tuple[int, ...]:
        return tuple(int(r) for r in self.deploy["regional_rows"][str(player)])
