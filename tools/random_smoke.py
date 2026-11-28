"""随机对局冒烟：随机走完若干整局，每一步之后把全部真值事件为双方各渲染一次，对照真值检查可见性。

用法：
    python tools/random_smoke.py [局数] [起始 seed]

它回答的是"有没有崩、有没有泄露"，不评价棋力。正式的回归保留在
``tests/acceptance/test_m2_visibility.py``（3 局）；改动引擎后可以在这里多跑几百局。
"""

import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.core.data.registry import DataRegistry  # noqa: E402
from nexus.core.engine.render import _render  # noqa: E402
from nexus.core.engine.rules_engine import RulesEngine  # noqa: E402
from nexus.core.enums import ActionKind, Phase  # noqa: E402

#: 只应给"单位的主人"看的事件
OWNER_ONLY = ("trap_triggered", "item_gained", "fragment_gained", "trap_identified", "trap_disarmed",
              "xp_gained", "rp_gained", "shield_gained", "move_bonus", "ep_restored", "hp_changed",
              "status_expired")
#: 只与其中列出的单位的主人有关的事件
INVOLVED_KEYS = ("caster", "target", "unit_id", "interceptor", "original", "source_unit")
INVOLVED_KINDS = ("delayed_cast", "delayed_resolved", "delayed_missed", "counter_attacked",
                  "vigilance_triggered", "intercepted", "chain_conducted")


def _owner(state, unit_id):
    return None if unit_id is None else state.units[unit_id].owner


def _sees(state, viewer, unit_id):
    record = state.players[viewer].unit_intel.get(unit_id)
    return record is not None and record.current_visible


def find_leaks(engine, viewer):
    """最近一次 apply 的真值事件在 viewer 眼里有没有多给的东西。返回问题列表（空列表 = 干净）。"""
    state = engine.state
    problems = []
    for raw in engine.last_events:
        data = raw.data
        kind = raw.kind
        shown = _render(state, engine.registry, viewer, raw)
        if shown is None:
            continue
        unit_id = data.get("unit_id")
        mine = unit_id is not None and _owner(state, unit_id) == viewer
        payload = shown.data

        def leak(why, kind=kind, payload=payload):
            problems.append((kind, why, dict(payload)))

        if kind in OWNER_ONLY and not mine:
            leak("只应给单位的主人")
        if kind == "scouted" and _owner(state, unit_id) != viewer:
            leak("侦察结果只给侦察者")
        if kind == "card_drawn" and data.get("player") != viewer:
            leak("抽到的牌只给本人")
        if kind == "unit_awakened" and not mine and not (data.get("forced") and raw.actor == viewer):
            leak("唤醒只给主人")
        if kind == "status_applied" and not mine and (
                not _sees(state, viewer, unit_id) or "source_unit_id" in payload or "remaining" in payload):
            leak("看不见的单位异常 / 来源")
        if kind in ("moved", "pushed") and not mine and not _sees(state, viewer, unit_id):
            leak("看不见的单位在动")
        if kind == "moved" and not mine and "path" in payload:
            leak("敌方移动路径")
        if kind == "attack_launched" and _owner(state, data["unit_id"]) != viewer:
            if "tiles" in payload or "exposed_to" in payload:
                leak("攻击覆盖的格")
            if not (_sees(state, viewer, data["unit_id"]) or viewer in data.get("exposed_to", ())):
                leak("看不见的施法者")
        if kind == "damage":
            parties = (_owner(state, data["target"]), _owner(state, data.get("source")))
            if viewer not in parties and (set(payload) != {"target", "amount"} or payload["amount"] <= 0
                                          or not _sees(state, viewer, data["target"])):
                leak("无关的第三方看到了伤害细节")
        if kind == "unit_knocked_out" and _owner(state, data["unit_id"]) != viewer and "cause" in payload:
            leak("死因可能暴露陷阱")
        if kind == "tile_cleared" and raw.actor != viewer and (
                not payload.get("cleared") or set(payload) != {"tile", "cleared"}):
            leak("格里原来有什么")
        if kind == "field_created" and "source_unit_id" in payload \
                and _owner(state, data["source_unit_id"]) != viewer:
            leak("场地的来源单位")
        if kind in INVOLVED_KINDS and viewer not in [_owner(state, data.get(key)) for key in INVOLVED_KEYS]:
            leak("与观看者无关")
    return problems


def legal_for(engine, player):
    """该玩家的合法命令。裂隙探索在 M3 接入之前先避开（它目前如实返回 NOT_IMPLEMENTED）。"""
    return [action for action in engine.legal_commands(player)
            if not (action.kind in (ActionKind.EXPLORE, ActionKind.MOVE_EXPLORE)
                    and engine.state.tiles[action.target_tile].content_kind.name == "RIFT")]


def play_random_game(registry, seed, max_steps=3000):
    """随机走完一局。返回 (引擎, 步数, 问题列表)。"""
    rng = random.Random(seed)
    engine = RulesEngine.new_game(registry, seed)
    problems = []
    steps = 0
    while engine.state.phase != Phase.FINISHED and steps < max_steps:
        result = engine.apply(rng.choice(legal_for(engine, engine.state.active_player)))
        if not result.accepted:
            problems.append(("apply", "合法命令被拒绝：" + str(result.error_code), {}))
            break
        for viewer in (0, 1):
            problems.extend(find_leaks(engine, viewer))
        steps += 1
    if engine.state.phase != Phase.FINISHED:
        problems.append(("game", "对局没有结束", {}))
    return engine, steps, problems


def main(argv):
    games = int(argv[1]) if len(argv) > 1 else 50
    first_seed = int(argv[2]) if len(argv) > 2 else 0
    registry = DataRegistry.load()
    problems = []
    rounds = 0
    started = time.time()
    for seed in range(first_seed, first_seed + games):
        engine, _steps, found = play_random_game(registry, seed)
        problems.extend((seed,) + problem for problem in found)
        rounds += engine.state.round
        for problem in found[:3]:
            print("seed %d: %s" % (seed, problem))
    print("局数 %d · 平均 %.1f 轮 · 问题 %d · 用时 %.1fs"
          % (games, rounds / max(1, games), len(problems), time.time() - started))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
