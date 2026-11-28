"""随机对局冒烟：随机走完若干整局，每一步之后把全部真值事件为双方各渲染一次，对照真值检查可见性。

用法：
    python tools/random_smoke.py [局数] [起始 seed] [策略]

它回答的是"有没有崩、有没有泄露"，不评价棋力。正式的回归保留在
``tests/acceptance/test_m2_visibility.py``；改动引擎后可以在这里多跑几百局。

策略（默认 ``uniform``）：
- ``uniform``：在合法命令里等概率挑一条。这样的对局几乎总是走到第 12 轮评分
- ``greedy``：偏好 宣言 > 占领遗迹 > 瞄准敌人的攻击 > 走向未归己方的遗迹，其余照旧随机，
  让"宣言 → 维持 / 取消 → 仪式结束"也出现在随机对局里
- ``both``：每个 seed 各走一局
"""

import collections
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.core.actions import ActionKind  # noqa: E402
from nexus.core.constants import neighbors  # noqa: E402
from nexus.core.data.registry import DataRegistry  # noqa: E402
from nexus.core.systems.board import can_cross  # noqa: E402
from nexus.core.engine.render import _render  # noqa: E402
from nexus.core.engine.rules_engine import RulesEngine  # noqa: E402
from nexus.core.enums import Phase, Terrain  # noqa: E402

#: 只应给"单位的主人"看的事件（有 player 字段的按 player 判断归属）
OWNER_ONLY = ("trap_triggered", "item_gained", "fragment_gained", "trap_identified", "trap_disarmed",
              "xp_gained", "rp_gained", "shield_gained", "move_bonus", "ep_restored", "hp_changed",
              "status_expired",
              # M3：手牌、培养、强化、额外 AP
              "ap_gained", "augment_candidates", "augment_triggered", "rift_opened", "choice_required",
              "card_discarded", "specialized", "eviolite_removed", "skill_learned", "skill_forgotten")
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
        if "player" in data:
            mine = data["player"] == viewer
        else:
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
        problems.extend(_m3_leaks(state, viewer, raw, mine, payload, leak))
    return problems


def _m3_leaks(state, viewer, raw, mine, payload, leak):
    """M3 的事件：每一条写明"别人最多能看到什么"。"""
    data, kind, problems = raw.data, raw.kind, []
    if kind == "explored" and raw.actor != viewer:
        target = data.get("target_unit")
        probed = data.get("content") == "enemy_dormant" and target is not None and _owner(state, target) == viewer
        if not probed and set(payload) - {"tile", "cleared"}:
            leak("别人的探索结果")                          # 只有"哪一格被清理了"是公开的
    if kind == "card_played" and not mine:
        if data.get("kind") == "weather":
            if set(payload) - {"player", "card", "kind"}:
                leak("天气卡以外的字段")
        elif set(payload) - {"player", "unit_id"} or (data.get("unit_id") is not None
                                                     and not _sees(state, viewer, data["unit_id"])):
            leak("对方的卡牌内容")
    if kind == "augment_chosen" and not mine and set(payload) != {"player"}:
        leak("对方选了哪个强化")
    if kind == "link_established" and _owner(state, data["unit_a"]) != viewer and set(payload) != {"player"}:
        leak("对方链接的类型或成员")
    if kind in ("evolved", "eviolite_equipped") and not mine and (
            not _sees(state, viewer, data["unit_id"]) or "replaced" in payload or "amount" in payload):
        leak("看不见的单位在进化 / 装备")
    if kind == "game_finished" and "vp" in payload:
        leak("结算细节不该出现在事件里")
    return problems


POLICIES = ("uniform", "greedy")


def legal_for(engine, player):
    """该玩家的合法命令（行动阶段与两个选择阶段；选择阶段只有轮到的人有）。"""
    return engine.legal_commands(player)


def _steps_to_relics(state, me, movement):
    """按这种移动方式，每一格到"最近的未归 me 的遗迹"的步数（四邻接广度优先，只看地形，不看单位）。"""
    goals = [tile for tile in range(len(state.tiles))
             if state.tiles[tile].terrain == Terrain.RELIC and state.tiles[tile].claim_owner != me]
    steps = dict.fromkeys(goals, 0)
    frontier = goals
    while frontier:
        nearer = []
        for tile in frontier:
            for other in neighbors(tile):
                if other not in steps and can_cross(movement, state.tiles[other].terrain, state.tiles[other].field):
                    steps[other] = steps[tile] + 1
                    nearer.append(other)
        frontier = nearer
    return steps


def _greedy_rank(state, action, steps_for):
    """"进取"策略的偏好档（越小越优先）。只看命令本身和棋盘上的占据 / 控制 / 地形（冒烟工具可以看真值）。"""
    me = action.actor_player
    if action.kind == ActionKind.DECLARE:
        return 0
    if action.kind == ActionKind.CLAIM:
        return 1
    if action.kind in (ActionKind.BASIC_ATTACK, ActionKind.SKILL) and action.target_tile is not None:
        occupant = state.tiles[action.target_tile].occupant_id
        if occupant is not None and state.units[occupant].owner != me:
            return 2
    if action.kind in (ActionKind.MOVE, ActionKind.MOVE_EXPLORE) and action.path:   # 走暗格用的是"移动探索"
        unit = state.units[action.unit_id]
        here = state.tiles[unit.position]
        if here.terrain == Terrain.RELIC and here.claim_owner == me:
            return 5                                   # 站在自己占领的遗迹上：不轻易离开
        steps = steps_for(unit.movement)
        if steps and steps.get(action.path[-1], 99) < steps.get(unit.position, 99):
            return 3                                   # 离最近的未占领遗迹更近了
    return 4


def choose_action(engine, rng, policy):
    """按策略从当前行动方的合法命令里挑一条；同一档内等概率。"""
    state = engine.state
    legal = legal_for(engine, state.active_player)
    if policy == "greedy":
        cache = {}

        def steps_for(movement):
            if movement not in cache:
                cache[movement] = _steps_to_relics(state, state.active_player, movement)
            return cache[movement]

        ranks = [_greedy_rank(state, action, steps_for) for action in legal]
        legal = [action for action, rank in zip(legal, ranks) if rank == min(ranks)]
    return rng.choice(legal)


def play_random_game(registry, seed, max_steps=3000, policy="uniform"):
    """随机走完一局（策略见 _greedy_rank）。返回 (引擎, 步数, 问题列表)。"""
    rng = random.Random(seed)
    engine = RulesEngine.new_game(registry, seed)
    problems = []
    steps = 0
    while engine.state.phase != Phase.FINISHED and steps < max_steps:
        result = engine.apply(choose_action(engine, rng, policy))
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
    policy = argv[3] if len(argv) > 3 else "uniform"
    if policy not in POLICIES + ("both",):
        print("未知的策略：%s（可选 %s）" % (policy, " / ".join(POLICIES + ("both",))))
        return 2
    policies = POLICIES if policy == "both" else (policy,)
    registry = DataRegistry.load()
    problems = []
    rounds = 0
    played = 0
    ends = collections.Counter()
    started = time.time()
    for seed in range(first_seed, first_seed + games):
        for name in policies:
            engine, _steps, found = play_random_game(registry, seed, policy=name)
            played += 1
            problems.extend((seed, name) + problem for problem in found)
            rounds += engine.state.round
            ends[engine.state.result.reason] += 1
            for problem in found[:3]:
                print("seed %d（%s）: %s" % (seed, name, problem))
    print("局数 %d（%s）· 平均 %.1f 轮 · 问题 %d · 结束方式 %s · 用时 %.1fs"
          % (played, "+".join(policies), rounds / max(1, played), len(problems),
             " ".join("%s %d" % item for item in sorted(ends.items())), time.time() - started))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
