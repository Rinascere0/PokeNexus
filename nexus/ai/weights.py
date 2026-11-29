"""``ai_weights.json``：规则 AI 的权重。它是 AI 的调参文件，不是规则数据——
不进 rulesetHash，改它不影响存档与回放。缺任何一个键都在加载时抛 ``WeightsError``。"""

import json
from pathlib import Path
from typing import Any, Dict

WEIGHTS_FILE = Path(__file__).resolve().parent / "ai_weights.json"

#: 必须存在的键：设计 07 §1.2 初始权重表里的各项，加上实现时补的各项
REQUIRED = (
    "scale", "declare", "block_declaration", "kill", "damage", "heal", "awaken", "relic",
    "step", "ap", "trap_risk",
    "survival", "danger", "ep", "empty_tile", "scout_info", "status", "wake_enemy", "counter_chance",
    "evolve", "specialize", "link", "emergency_wake", "contest_relic", "lose_relic", "cover",
    "guard", "draw", "enemy_core_bonus", "central_relic_bonus",
    "item_value", "fragment_value", "rift_value", "enemy_info_value", "trap_value",
    "dark_tiles_half", "dark_tiles_central_rows", "home_contents", "central_partners_each_side",
    "clue_likelihood", "status_value", "card_keep_value",
)
REQUIRED_TABLES = {
    "home_contents": ("item", "fragment", "trap", "rift", "partner"),
    "clue_likelihood": ("item", "energy", "life", "electric", "none"),
    "status_value": ("leech", "poison", "sleep", "freeze", "burn", "weaken", "bind", "electrified", "taunt",
                     "mark"),
    "card_keep_value": ("potion", "energy_drink", "evolution_stone", "eviolite", "smoke_bomb", "scanner",
                        "rain_dance", "sunny_day", "tm_protect", "tm_energy_ball", "tm_agility"),
}


class WeightsError(Exception):
    """权重文件缺键或类型不对。"""


class Weights(object):
    """读进来的权重。标量是属性，表是只读的字典。"""

    __slots__ = ("_tables", "_values")  # type: tuple

    def __init__(self, raw: Dict[str, Any]) -> None:
        missing = [key for key in REQUIRED if key not in raw]
        if missing:
            raise WeightsError("ai_weights.json 缺少键：%s" % ", ".join(missing))
        tables = {}  # type: Dict[str, Dict[str, Any]]
        values = {}  # type: Dict[str, Any]
        for key in REQUIRED:
            value = raw[key]
            if key in REQUIRED_TABLES:
                if not isinstance(value, dict):
                    raise WeightsError("ai_weights.json：%s 必须是对象" % key)
                absent = [name for name in REQUIRED_TABLES[key] if name not in value]
                if absent:
                    raise WeightsError("ai_weights.json：%s 缺少 %s" % (key, ", ".join(absent)))
                tables[key] = dict(value)
            else:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise WeightsError("ai_weights.json：%s 必须是数值" % key)
                values[key] = value
        object.__setattr__(self, "_tables", tables)
        object.__setattr__(self, "_values", values)

    def __getattr__(self, name: str) -> Any:
        try:
            return self._values[name]
        except KeyError:
            raise AttributeError(name)

    def table(self, name: str) -> Dict[str, Any]:
        return self._tables[name]

    @classmethod
    def load(cls, path: Path = WEIGHTS_FILE) -> "Weights":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise WeightsError("无法读取 %s：%s" % (path, exc))
        if not isinstance(raw, dict):
            raise WeightsError("%s 必须是对象" % path)
        return cls(raw)
