"""CHOOSE 的候选命令：第 2/5/8 轮的强化三选一、裂隙强化、战斗惯性的免费移动。

需要指定单位的强化对每种指定组合各给一个候选（孤高王者 1 只；最终共鸣从激活单位里选 2 只）。
每方最多 6 只单位，组合数很小。
"""

from itertools import combinations
from typing import Any, Dict, List

from ..actions import GameAction
from ..data.registry import DataRegistry
from ..enums import ActionKind

SKIP = "skip"


def _with_units(player: int, revision: int, route: str, augment_id: str, units: List[int],
                designate: int) -> List[GameAction]:
    count = min(designate, len(units))
    out = []  # type: List[GameAction]
    for group in combinations(sorted(units), count):
        ids = [augment_id] + ["unit:%d" % uid for uid in group]
        out.append(GameAction(player, revision, ActionKind.CHOOSE, route=route, choice_ids=ids))
    return out


def _augment_choices(view: Dict[str, Any], rules: DataRegistry, player: int, revision: int,
                     route: str, augment_id: str) -> List[GameAction]:
    own = view["own_units"]
    if augment_id == "lone_monarch":                   # 任意存活单位
        units = [int(u["id"]) for u in own if u["life"] != "DEFEATED"]
    else:                                              # 最终共鸣：存活激活单位
        units = [int(u["id"]) for u in own if u["life"] == "ACTIVE"]
    return _with_units(player, revision, route, augment_id, units,
                       int(rules.augments[augment_id].designate))


def choose_candidates(view: Dict[str, Any], rules: DataRegistry, player: int, revision: int) -> List[GameAction]:
    pending = view["pending"]
    if pending is not None:
        if pending["kind"] == "momentum_move":
            ids = [SKIP] + [str(tile) for tile in pending["context"]["options"]]
            return [GameAction(player, revision, ActionKind.CHOOSE, route="momentum", choice_ids=[item])
                    for item in ids]
        out = [GameAction(player, revision, ActionKind.CHOOSE, route="rift", choice_ids=[SKIP])]
        for augment_id in pending["context"]["candidates"]:
            out.extend(_augment_choices(view, rules, player, revision, "rift", augment_id))
        return out
    choice = view["augment"]
    if choice is None or choice["chosen"] is not None:
        return []
    out = []  # type: List[GameAction]
    for candidate in choice["candidates"]:
        out.extend(_augment_choices(view, rules, player, revision, "augment", candidate["id"]))
    return out
