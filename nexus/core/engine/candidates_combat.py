"""技能的候选命令生成。每个候选都会再过一遍 ``validate``，所以这里只需要"不遗漏"。

搜索类技能（选最多 2 格侦察）只枚举单格候选：界面由玩家逐格点选，AI 用单格即可。
"""

from typing import Any, Dict, List

from ..actions import GameAction
from ..constants import line_tiles, neighbors, within
from ..enums import ActionKind
from .viewutil import scout_target_problem
from .validator_combat import targetable_enemy_at


def _skill_range(view: Dict[str, Any], unit: Dict[str, Any], skill: Dict[str, Any]) -> int:
    extra = 1 if skill["shape"] == "line" and view["tiles"][unit["position"]]["terrain"] == "high" else 0
    return int(skill["range"]) + extra


def skill_candidates(view: Dict[str, Any], unit: Dict[str, Any], skill: Dict[str, Any],
                     player: int, revision: int) -> List[GameAction]:
    uid = int(unit["id"])
    position = unit["position"]
    tiles = view["tiles"]
    shape = skill["shape"]
    rng = _skill_range(view, unit, skill)
    out = []  # type: List[GameAction]

    def make(**kwargs: Any) -> GameAction:
        return GameAction(player, revision, ActionKind.SKILL, unit_id=uid, skill_id=skill["id"], **kwargs)

    if shape == "self":
        scout = None
        for effect in skill["effects"]:
            if effect["op"] == "scout":
                scout = effect
        if scout is None:
            out.append(make())
        else:
            for tile in within(position, int(scout["range"])):
                if scout_target_problem(view, tiles[tile]) is None:
                    out.append(make(payload={"scout_tiles": [tile]}))
    elif shape == "melee":
        for tile in neighbors(position):
            if targetable_enemy_at(view, tile) is not None:
                out.append(make(target_tile=tile))
    elif shape == "line":
        for direction in range(4):
            for tile in line_tiles(position, direction, rng):
                if tiles[tile]["terrain"] == "wall":
                    break                          # 公开地形：岩壁之后打不到
                out.append(make(target_tile=tile))
    elif shape == "blast":
        out.append(make())
    elif shape == "target":
        for tile in within(position, rng):
            out.append(make(target_tile=tile))
    elif shape == "global":
        for enemy in view["enemy_units"]:
            if enemy["visible"] and not enemy["defeated"]:
                out.append(make(target_unit=enemy["token"]))
    return out
