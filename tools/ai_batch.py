"""无界面批量对局：规则 AI 对规则 AI，经对局控制器走完整局，输出 CSV 与汇总。

用法：
    python tools/ai_batch.py --games 100 --seed 1 --out stats/batch.csv [--workers 4]

这些是**观测值**：先手胜率、路线占比、对局长度、激活与探索的数量……不把任何平衡目标当作已验证。
``tests/acceptance/test_m4_app.py``（T36）调用这里的 ``run_games`` 做 100 局回归。
"""

import argparse
import csv
import sys
import time
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.ai.base import AgentContext  # noqa: E402
from nexus.ai.rule_agent import RuleAgent  # noqa: E402
from nexus.app.match_controller import ControllerState, MatchController  # noqa: E402
from nexus.core.data.registry import DataRegistry  # noqa: E402
from nexus.core.enums import UnitLife  # noqa: E402

COLUMNS = (
    "seed", "rounds", "winner", "first_mover_win", "route", "reason",
    "p0_activated", "p1_activated", "p0_kills", "p1_kills", "commands", "illegal_attempts", "capped",
    "p0_augmented", "p1_augmented", "p0_cp", "p1_cp", "p0_rp", "p1_rp",
    "p0_awakened", "p1_awakened", "p0_evolved", "p1_evolved", "p0_damage", "p1_damage",
    "p0_explores", "p1_explores", "decide_ms_max", "seconds",
    # 规格书 §15 的统计：各类 AP 消耗（合计，以及"种类:AP;种类:AP"）、探索收益、辉石次数、强化选择（强化 ID）
    "p0_ap", "p1_ap", "p0_ap_by_kind", "p1_ap_by_kind",
    "p0_items", "p1_items", "p0_fragments", "p1_fragments", "p0_rifts", "p1_rifts", "p0_traps", "p1_traps",
    "p0_eviolites", "p1_eviolites", "p0_augments", "p1_augments",
)

_REGISTRY = None  # type: Any
_DECIDE_MAX = [0.0]   # 本进程里最长的一次 AI 决策（秒）


def registry() -> DataRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = DataRegistry.load()
    return _REGISTRY


class TimedRuleAgent(RuleAgent):
    """规则 AI，顺便记下每次决策的耗时。"""

    def decide(self, context: AgentContext):
        started = time.perf_counter()
        action = super().decide(context)
        _DECIDE_MAX[0] = max(_DECIDE_MAX[0], time.perf_counter() - started)
        return action


def play(seed: int) -> Dict[str, Any]:
    """跑完一局 AI 对 AI，返回一行统计。"""
    _DECIDE_MAX[0] = 0.0
    started = time.perf_counter()
    controller = MatchController(registry(), TimedRuleAgent)
    controller.new_game(seed, ai_players=(0, 1))
    guard = 0
    while controller.state != ControllerState.FINISHED:
        controller.pump()
        guard += 1
        if guard > 50:
            raise RuntimeError("seed %d：对局没有结束（第 %d 轮）" % (seed, controller.engine.state.round))
    state = controller.engine.state
    result = state.result
    spec = controller.spectator_view()
    players = spec["players"]
    units = spec["units"]

    def active(player: int) -> int:
        return sum(1 for u in units if u["owner"] == player and u["life"] == UnitLife.ACTIVE.name)

    def rp(player: int) -> int:
        return sum(int(u["rp"]) for u in units if u["owner"] == player and u["life"] != UnitLife.DEFEATED.name)

    stats = [p["stats"] for p in players]

    def ap(player: int) -> int:
        return sum(int(value) for value in stats[player]["ap_spent"].values())

    def ap_by_kind(player: int) -> str:
        spent = stats[player]["ap_spent"]
        return ";".join("%s:%d" % (key.lower(), int(spent[key])) for key in sorted(spent) if int(spent[key]) > 0)

    row = {
        "seed": seed, "rounds": int(state.round),
        "winner": {0: "", 1: "P0", 2: "P1", 3: "draw"}.get(int(result.outcome), str(result.outcome)),
        "first_mover_win": int(result.outcome == 1),         # 首轮先手是玩家 0
        "route": result.route.name.lower() if result.route is not None else "",
        "reason": result.reason,
        "p0_activated": active(0), "p1_activated": active(1),
        "p0_kills": stats[0]["kills"], "p1_kills": stats[1]["kills"],
        "commands": len(controller.records),
        "illegal_attempts": controller.illegal_attempts, "capped": controller.capped_commands,
        "p0_augmented": len(players[0]["augments"]), "p1_augmented": len(players[1]["augments"]),
        "p0_cp": players[0]["cp"], "p1_cp": players[1]["cp"], "p0_rp": rp(0), "p1_rp": rp(1),
        "p0_awakened": stats[0]["awakens"], "p1_awakened": stats[1]["awakens"],
        "p0_evolved": stats[0]["evolves"], "p1_evolved": stats[1]["evolves"],
        "p0_damage": stats[0]["damage_dealt"], "p1_damage": stats[1]["damage_dealt"],
        "p0_explores": stats[0]["explores"], "p1_explores": stats[1]["explores"],
        "decide_ms_max": round(1000.0 * _DECIDE_MAX[0], 1),
        "seconds": round(time.perf_counter() - started, 2),
        "p0_ap": ap(0), "p1_ap": ap(1), "p0_ap_by_kind": ap_by_kind(0), "p1_ap_by_kind": ap_by_kind(1),
        "p0_items": stats[0]["items_found"], "p1_items": stats[1]["items_found"],
        "p0_fragments": stats[0]["fragments_found"], "p1_fragments": stats[1]["fragments_found"],
        "p0_rifts": stats[0]["rifts_found"], "p1_rifts": stats[1]["rifts_found"],
        "p0_traps": stats[0]["traps_triggered"], "p1_traps": stats[1]["traps_triggered"],
        "p0_eviolites": stats[0]["eviolites"], "p1_eviolites": stats[1]["eviolites"],
        "p0_augments": "|".join(players[0]["augments"]), "p1_augments": "|".join(players[1]["augments"]),
    }
    return dict((key, row[key]) for key in COLUMNS)


def _worker(seed: int) -> Dict[str, Any]:
    return play(seed)


def run_games(seeds, workers: int = 1) -> List[Dict[str, Any]]:
    """跑若干局。``workers`` > 1 时用进程池（每局独立，互不影响）。结果按 seeds 的顺序。"""
    seeds = list(seeds)
    if workers <= 1 or len(seeds) < 2:
        return [play(seed) for seed in seeds]
    with Pool(min(workers, len(seeds))) as pool:
        return pool.map(_worker, seeds)


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    games = len(rows)
    counts = {}  # type: Dict[str, int]
    for row in rows:
        counts[row["route"] or row["reason"]] = counts.get(row["route"] or row["reason"], 0) + 1
    return {
        "games": games,
        "p0_wins": sum(1 for r in rows if r["winner"] == "P0"),
        "p1_wins": sum(1 for r in rows if r["winner"] == "P1"),
        "draws": sum(1 for r in rows if r["winner"] == "draw"),
        "first_mover_wins": sum(r["first_mover_win"] for r in rows),
        "rounds_mean": round(sum(r["rounds"] for r in rows) / float(games), 2) if games else 0.0,
        "rounds_max": max([r["rounds"] for r in rows] or [0]),
        "commands_mean": round(sum(r["commands"] for r in rows) / float(games), 1) if games else 0.0,
        "illegal_attempts": sum(r["illegal_attempts"] for r in rows),
        "capped": sum(r["capped"] for r in rows),
        "decide_ms_max": max([r["decide_ms_max"] for r in rows] or [0.0]),
        "endings": counts,
        "activated_mean": (round(sum(r["p0_activated"] + r["p1_activated"] for r in rows) / float(2 * games), 2)
                           if games else 0.0),
        "awakened_mean": (round(sum(r["p0_awakened"] + r["p1_awakened"] for r in rows) / float(2 * games), 2)
                          if games else 0.0),
        "kills_mean": (round(sum(r["p0_kills"] + r["p1_kills"] for r in rows) / float(games), 2) if games else 0.0),
    }


def write_csv(rows: List[Dict[str, Any]], path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="规则 AI 对 AI 的批量对局（无界面）")
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1, help="第一局的 seed，之后逐局加一")
    parser.add_argument("--out", default=str(ROOT / "stats" / "batch.csv"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    seeds = list(range(args.seed, args.seed + args.games))
    started = time.perf_counter()
    rows = run_games(seeds, args.workers)
    target = write_csv(rows, args.out)
    summary = summarize(rows)
    print("局数 %d，耗时 %.1fs，已写入 %s" % (summary["games"], time.perf_counter() - started, target))
    for key, value in summary.items():
        print("  %-18s %s" % (key, value))
    clean = not summary["illegal_attempts"] and not summary["capped"] and summary["rounds_max"] <= 12
    print("结论：%s" % ("没有非法命令、没有触发命令上限、全部在 12 轮内终局" if clean else "存在问题，见上表"))
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
