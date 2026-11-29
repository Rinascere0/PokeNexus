"""M4：对局控制器、存档与回放（T34）、100 局规则 AI 对 AI（T36）。

- 控制器：热座换人必经交接、交接期间屏幕上没有任何一方的数据；人机模式人始终是观看者；
  AI 的非法命令被计数并替换；每轮命令上限；全知视图只在对局结束后才有
- 存档：事务边界上的往返、选择阶段中间的往返、原子写、拒绝不匹配 / 损坏的文件且不动磁盘
- 回放：导出后逐步重放哈希一致、每一步的玩家投影与当时看到的一字不差、篡改必被发现、全知回放要终局
- T36：100 局 AI 对 AI 全部在 12 轮内终局，没有非法命令，没有触发命令上限
"""

import contextlib
import importlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from nexus.ai.base import AgentContext, IGameAgent
from nexus.ai.rule_agent import RuleAgent
from nexus.app import replay_service, save_service
from nexus.app.match_controller import ControllerState as S
from nexus.app.match_controller import MatchController
from nexus.core.actions import ActionKind, GameAction
from nexus.core.enums import Phase
from tests.helpers import registry

ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPT = RuleAgent()          # 替人类执子的脚本：人类座位也交给规则 AI 决定，好让整局自动走完
CHOICE_KINDS = ("DRAFT_PICK", "DEPLOY", "CHOOSE")


def load_tool(name: str):
    """按文件加载 tools/ 下的脚本（它们不是包）。"""
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / ("%s.py" % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def turn(controller: MatchController, script: IGameAgent):
    """推进一个状态。若这一步执行了命令，返回引擎的结果；否则返回 None。"""
    if controller.state == S.ACTING:
        return controller.submit(script.decide(controller.context()))
    if controller.state == S.AI_TURN:
        return controller.ai_step()
    if controller.state == S.PRESENTING:
        controller.presentation_done()
    elif controller.state == S.HANDOFF:
        controller.confirm_handoff()
    return None


def drive(controller: MatchController, script: IGameAgent, stop=None, on_state=None, limit: int = 8000) -> list:
    """一直推进到对局结束（或 ``stop(controller)`` 成立）。返回经过的状态序列。"""
    trace = []
    for _step in range(limit):
        if controller.state in (S.IDLE, S.FINISHED) or (stop is not None and stop(controller)):
            return trace
        trace.append(controller.state)
        if on_state is not None:
            on_state(controller)
        result = turn(controller, script)
        assert result is None or result.accepted, (controller.state, result)
    raise AssertionError("对局在 %d 步内没有停下来" % limit)


def play(seed: int, ai_players=(), fast_handoff=False, stop=None, cap=None) -> MatchController:
    controller = MatchController(registry(), RuleAgent, fast_handoff=fast_handoff)
    if cap is not None:
        controller.command_cap = cap
    controller.new_game(seed, ai_players=ai_players)
    drive(controller, SCRIPT, stop=stop)
    return controller


def dumps(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False)


def disk_full(*_args, **_kwargs):
    raise OSError("disk full")


def watch(controller: MatchController, script: IGameAgent, limit: int) -> dict:
    """热座对局的逐步核对：推进最多 limit 个状态，每一步都检查交接与保密。返回统计。"""
    smoke = load_tool("random_smoke")
    expected = {}                      # 上一步之后，每个玩家各自应看到的事件
    stats = {"states": 0, "HANDOFF": 0, "PRESENTING": 0, "reveals": 0}
    previous = (None, None)            # 上一个状态的 (状态, 观看者)
    handoff_to = None                  # 最近一次交接交给谁
    reveal_pending = False             # 那次交接之后要不要向本人揭示暗牌
    while controller.state != S.FINISHED and stats["states"] < limit:
        state, viewer = controller.state, controller.viewer
        stats["states"] += 1
        stats[state] = stats.get(state, 0) + 1
        if state == S.HANDOFF:
            # 交接期间：没有观看者、没有事件、没有可提交的命令、没有任何揭示
            assert (controller.view(), controller.events, controller.options(), controller.reveal) == (
                None, [], [], None)
            handoff_to, reveal_pending = controller.handoff_to, controller.handoff_reveal
        else:
            # 观看者换了人，中间必须经过一次交接
            assert viewer == previous[1] or previous[0] == S.HANDOFF, (previous, (state, viewer))
        if state == S.PRESENTING:
            assert controller.view()["meta"]["viewer"] == viewer == handoff_to
            assert controller.events == expected[viewer]                     # 每个人看自己眼里的那一份
            assert smoke.find_leaks(controller.engine, viewer) == []          # 逐事件对照真值：没有多给
            assert (controller.reveal is not None) == reveal_pending           # 揭示只跟在带标记的交接之后
            if reveal_pending:
                stats["reveals"] += 1
                picked = controller.engine.state.players[viewer].roster_ids[-1]      # 只揭示给自己刚选的暗牌
                slot = controller.engine.state.draft.slots[picked]
                assert (controller.reveal["unit_id"], controller.reveal["species_id"]) == (picked, slot.species_id)
                assert (slot.owner, slot.is_open) == (viewer, False)
                theirs = dumps(controller.engine.view_for(1 - viewer))                # 另一位的眼里没有它的身份
                assert slot.species_id not in theirs and controller.reveal["name"] not in theirs
            reveal_pending = False
        elif state == S.ACTING:
            assert (viewer, controller.engine.state.active_player) == (handoff_to, handoff_to)
        previous = (state, viewer)
        if state == S.ACTING:
            result = controller.submit(script.decide(controller.context()))
            assert result.accepted
            expected = dict((p, list(controller.engine.events_for(p))) for p in (0, 1))
        else:
            turn(controller, script)
    return stats


class TestHotseatHandoff(unittest.TestCase):
    def test_the_device_is_handed_over_and_nothing_is_on_screen_in_between(self):
        controller = MatchController(registry(), RuleAgent)
        controller.new_game(5)
        stats = watch(controller, SCRIPT, limit=100000)
        self.assertEqual(controller.state, S.FINISHED)
        self.assertEqual(stats["PRESENTING"], 2 * len(controller.records))   # 每条命令：行动者一份、另一位一份
        self.assertGreaterEqual(stats["HANDOFF"], len(controller.records))    # 每次换人都经过交接
        self.assertGreater(stats["reveals"], 0)                               # 这局里有暗牌被选

    def test_fast_handoff_only_shows_the_overlay(self):
        controller = MatchController(registry(), RuleAgent, fast_handoff=True)
        controller.new_game(5)
        shown = []
        drive(controller, SCRIPT, on_state=lambda c: shown.append((c.state, c.viewer, len(c.records))))
        presentations = [(viewer, count) for state, viewer, count in shown if state == S.PRESENTING]
        self.assertEqual(len(presentations), len(controller.records))        # 每条命令只播给行动者本人
        self.assertTrue(all(viewer == controller.records[count - 1].actor for viewer, count in presentations))

    def test_pump_stops_when_a_human_must_act(self):
        controller = MatchController(registry(), RuleAgent)
        controller.new_game(1)
        self.assertEqual((controller.state, controller.handoff_to), (S.HANDOFF, 0))   # 开局先交接
        controller.pump()                                                            # pump 放行交接，停在人类要行动
        self.assertEqual((controller.state, controller.viewer), (S.ACTING, 0))
        self.assertEqual(controller.engine.state.revision, 0)                        # 没有替人类走任何命令


class TestVersusAi(unittest.TestCase):
    def test_the_human_keeps_watching_while_the_ai_plays(self):
        controller = MatchController(registry(), RuleAgent)
        controller.new_game(5, ai_players=(1,))
        observed = []
        active_at = []
        drive(controller, SCRIPT, on_state=lambda c: (observed.append((c.state, c.viewer, len(c.options()))),
                                                       active_at.append(c.engine.state.active_player)))
        self.assertEqual(controller.state, S.FINISHED)
        self.assertNotIn(S.HANDOFF, [entry[0] for entry in observed])
        for (state, viewer, option_count), active in zip(observed, active_at):
            self.assertEqual(viewer, 0)                                      # 人机模式：人始终是观看者
            if state == S.ACTING:
                self.assertEqual(active, 0)
                self.assertGreater(option_count, 0)
            elif state == S.AI_TURN:
                self.assertEqual((active, option_count), (1, 0))             # AI 行动期间人不许提交
        self.assertTrue(all(record.ai == (record.actor == 1) for record in controller.records))


class TestAiSafety(unittest.TestCase):
    class Rogue(object):
        """总是给出同一个答案的"AI"：用来检验控制器对非法 / 缺失答案的处理。"""
        def __init__(self, answer) -> None:
            self.answer = answer

        def decide(self, context: AgentContext) -> GameAction:
            return self.answer

    def test_an_answer_outside_the_legal_set_is_counted_and_replaced(self):
        controller = MatchController(registry(), lambda: self.Rogue(GameAction(0, 0, ActionKind.EMERGENCY_WAKE)))
        controller.new_game(1, ai_players=(0, 1))
        drive(controller, SCRIPT)
        self.assertEqual(controller.illegal_attempts, len(controller.records))
        self.assertEqual((controller.state, controller.engine.state.round), (S.FINISHED, 12))   # 替它交的命令让对局照常走完

    def test_no_answer_at_all_is_handled_the_same_way(self):
        controller = MatchController(registry(), lambda: self.Rogue(None))
        controller.new_game(2, ai_players=(0, 1))
        drive(controller, SCRIPT)
        self.assertEqual((controller.state, controller.illegal_attempts), (S.FINISHED, len(controller.records)))

    def test_the_per_round_cap_forces_an_end(self):
        controller = play(2, ai_players=(0, 1), cap=3)
        segments = []                        # 每一段 = 某个玩家在一轮里交的全部命令（以 END 收尾）
        for actor in (0, 1):
            current = []
            for record in controller.records:
                if record.actor != actor or record.kind in CHOICE_KINDS:
                    continue                                   # 选秀 / 部署 / 选择不计入上限
                current.append(record.kind)
                if record.kind == ActionKind.END.name:
                    segments.append(current)
                    current = []
        self.assertEqual(len(segments), 2 * 12)                 # 12 轮，双方各结束一次
        self.assertTrue(all(len(kinds) <= 4 for kinds in segments), segments)   # 3 条 + 被强制的 END
        self.assertEqual(controller.capped_commands, 2 * 12)    # 这局里每一轮双方都撞到了上限
        self.assertEqual(controller.illegal_attempts, 0)


class TestSpectatorView(unittest.TestCase):
    def test_the_spectator_view_is_refused_until_the_game_is_over(self):
        controller = play(3, stop=lambda c: len(c.records) >= 40)
        with self.assertRaises(RuntimeError):
            controller.spectator_view()
        drive(controller, SCRIPT)
        spec = controller.spectator_view()
        self.assertEqual((spec["meta"]["omniscient"], spec["meta"]["viewer"]), (True, None))
        self.assertEqual(len(spec["players"]), 2)
        self.assertTrue(all("hand" in p and "stats" in p and "roster" in p for p in spec["players"]))


class TestSave(unittest.TestCase):
    def test_a_save_round_trips_at_a_transaction_boundary_and_both_games_end_the_same_way(self):
        controller = play(9, stop=lambda c: len(c.records) >= 60)
        with tempfile.TemporaryDirectory() as folder:
            path = save_service.default_path(Path(folder), controller.engine.state.seed)
            save_service.save(registry(), controller.engine, path, controller.settings())
            self.assertTrue(path.name.endswith("_9.json"))
            loaded = save_service.load(registry(), path)
            self.assertEqual(loaded.engine.state_hash(), controller.engine.state_hash())
            self.assertEqual((loaded.options, loaded.settings), (controller.engine.options(), controller.settings()))
            resumed = MatchController(registry(), RuleAgent, fast_handoff=controller.fast_handoff)
            resumed.attach(loaded.engine, loaded.settings["ai_players"])
            drive(controller, SCRIPT)
            drive(resumed, SCRIPT)
            self.assertEqual((controller.state, resumed.state), (S.FINISHED, S.FINISHED))
            self.assertEqual(resumed.engine.state_hash(), controller.engine.state_hash())
            self.assertEqual([r.kind for r in resumed.records], [r.kind for r in controller.records[60:]])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["settings"], controller.settings())

    def test_saving_inside_a_choice_phase_keeps_the_pending_choice(self):
        for phase in (Phase.AUGMENT_CHOICE, Phase.PENDING_CHOICE):
            with self.subTest(phase=phase):
                controller = None
                for seed in range(1, 40):
                    controller = play(seed, stop=lambda c: c.engine.state.phase == phase)
                    if controller.engine.state.phase == phase:
                        break
                self.assertEqual(controller.engine.state.phase, phase, "40 局里都没有遇到这个阶段")
                decider = controller.engine.state.active_player
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "choice.json"
                    save_service.save(registry(), controller.engine, path)
                    loaded = save_service.load(registry(), path)
                    self.assertEqual(loaded.engine.state.phase, phase)
                    self.assertEqual(dumps(loaded.engine.view_for(decider)),
                                     dumps(controller.engine.view_for(decider)))   # 候选与待选择原样保留
                    self.assertEqual([o.action.to_dict() for o in loaded.engine.command_options(decider)],
                                     [o.action.to_dict() for o in controller.engine.command_options(decider)])

    def test_saves_are_never_overwritten_and_a_failed_write_leaves_nothing_behind(self):
        controller = play(1, stop=lambda c: len(c.records) >= 12)
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            path = home / "one.json"
            save_service.save(registry(), controller.engine, path, {"note": 1})
            original = path.read_bytes()
            with self.assertRaises(save_service.SaveError):
                save_service.save(registry(), controller.engine, path, {"note": 2})
            self.assertEqual(path.read_bytes(), original)                  # 原存档没被动过
            first = save_service.default_path(home, 1)
            first.touch()
            second = save_service.default_path(home, 1)                    # 同一秒、同一 seed：换名字，不覆盖
            self.assertTrue(second.name.startswith(first.stem + "_") and second != first)
            replace = save_service.os.replace
            save_service.os.replace = disk_full
            try:
                with self.assertRaises(OSError):
                    save_service.save(registry(), controller.engine, home / "two.json")
            finally:
                save_service.os.replace = replace
            self.assertEqual(sorted(p.name for p in home.iterdir()), sorted(["one.json", first.name]))   # 没有半截的临时文件
            save_service.save(registry(), controller.engine, path, {"note": 3}, overwrite=True)
            self.assertNotEqual(path.read_bytes(), original)

    def test_mismatched_or_damaged_files_are_refused_and_left_alone(self):
        controller = play(1, stop=lambda c: len(c.records) >= 12)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.json"
            save_service.save(registry(), controller.engine, path)
            good = json.loads(path.read_text(encoding="utf-8"))
            players = json.loads(json.dumps(good["state"]["players"]))
            players[0]["ap"] = -1
            state = good["state"]
            cases = {
                "格式版本": dict(good, schema_version=99),
                "规则集不一致": dict(good, ruleset_hash="0" * 64),
                "哈希链": dict(good, state=dict(state, seed=state["seed"] + 1)),
                "不合法": dict(good, state=dict(state, players=players)),
                "无法解析": dict(good, state={"not": "a state"}),
            }
            for word, payload in cases.items():
                with self.subTest(word=word):
                    path.write_text(json.dumps(payload), encoding="utf-8")
                    before = path.read_bytes()
                    with self.assertRaises(save_service.SaveError) as caught:
                        save_service.load(registry(), path)
                    self.assertIn(word, str(caught.exception))
                    self.assertEqual(path.read_bytes(), before)            # 拒绝之后文件原封不动
            path.write_text(json.dumps(good)[:-40], encoding="utf-8")
            with self.assertRaises(save_service.SaveError):
                save_service.load(registry(), path)

    def test_list_saves_shows_newest_first_and_flags_bad_files(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "broken.json").write_text("{", encoding="utf-8")
            (Path(folder) / "settings.json").write_text("{}", encoding="utf-8")
            names = []
            for seed in (3, 1, 2):
                controller = play(seed, stop=lambda c: len(c.records) >= 14)
                names.append(save_service.save(registry(), controller.engine,
                                                save_service.default_path(Path(folder), seed), {"seed": seed}).name)
            listing = save_service.list_saves(folder)
            self.assertEqual(listing[-1]["name"], "broken.json")            # 最旧的在最后；坏文件不挡住其余的
            self.assertIn("error", listing[-1])
            self.assertEqual([entry["name"] for entry in listing[:-1]], list(reversed(names)))
            self.assertEqual([entry["settings"]["seed"] for entry in listing[:-1]], [2, 1, 3])


class TestReplay(unittest.TestCase):
    @staticmethod
    def record(controller: MatchController) -> list:
        """走完一局，并在每条命令之后记下双方各自的投影。"""
        views = [[dumps(controller.engine.view_for(p)) for p in (0, 1)]]
        while controller.state != S.FINISHED:
            if controller.state == S.ACTING:
                result = controller.submit(SCRIPT.decide(controller.context()))
            elif controller.state == S.AI_TURN:
                result = controller.ai_step()
            else:
                turn(controller, SCRIPT)
                continue
            assert result.accepted
            views.append([dumps(controller.engine.view_for(p)) for p in (0, 1)])
        return views

    def test_an_exported_replay_reproduces_every_hash_and_every_view(self):
        controller = MatchController(registry(), RuleAgent)
        controller.new_game(4, ai_players=(0, 1))
        views = self.record(controller)
        with tempfile.TemporaryDirectory() as folder:
            path = replay_service.export(registry(), controller.engine, Path(folder) / "r.json")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual((payload["seed"], len(payload["commands"]), len(payload["hashes"])),
                             (4, len(controller.records), len(controller.records)))
            player = replay_service.ReplayPlayer.load(registry(), path)
            self.assertEqual(player.length, len(views))
            for index in range(player.length):
                for side in (0, 1):
                    self.assertEqual(dumps(player.view_for(side, index)), views[index][side])
            self.assertEqual(dumps(player.spectator_view()), dumps(controller.spectator_view()))
            self.assertTrue(player.finished)
            self.assertEqual(player.meta["result"]["outcome"], controller.engine.state.result.outcome.name)
            self.assertEqual(player.meta["options"], controller.engine.options())
            player.seek(0)
            self.assertEqual(player.step_back(), False)
            self.assertEqual([player.step_forward() for _ in range(player.length)],
                             [True] * (player.length - 1) + [False])

    def test_a_tampered_replay_is_caught(self):
        controller = play(7, ai_players=(0, 1), stop=lambda c: len(c.records) >= 30)
        with tempfile.TemporaryDirectory() as folder:
            path = replay_service.export(registry(), controller.engine, Path(folder) / "r.json")
            good = json.loads(path.read_text(encoding="utf-8"))
            replay_service.ReplayPlayer.load(registry(), path)              # 没动过的能通过
            swapped = json.loads(json.dumps(good))
            swapped["commands"][10], swapped["commands"][11] = swapped["commands"][11], swapped["commands"][10]
            altered = json.loads(json.dumps(good))
            altered["hashes"][5] = ("0" if altered["hashes"][5][0] != "0" else "1") + altered["hashes"][5][1:]
            shorter = json.loads(json.dumps(good))
            shorter["hashes"] = shorter["hashes"][:-1]
            options = json.loads(json.dumps(good))
            options["options"] = {"intercept_enabled": [False, False]}
            renamed = json.loads(json.dumps(good))
            renamed["ruleset_hash"] = "f" * 64
            for number, payload in enumerate((swapped, altered, shorter, options, renamed)):
                with self.subTest(number=number):
                    target = Path(folder) / ("bad%d.json" % number)
                    target.write_text(json.dumps(payload), encoding="utf-8")
                    with self.assertRaises(replay_service.ReplayError):
                        replay_service.ReplayPlayer.load(registry(), target)

    def test_omniscient_replay_requires_a_finished_game(self):
        controller = play(7, ai_players=(0, 1), stop=lambda c: len(c.records) >= 40)
        with tempfile.TemporaryDirectory() as folder:
            path = replay_service.export(registry(), controller.engine, Path(folder) / "open.json")
            player = replay_service.ReplayPlayer.load(registry(), path)
            self.assertFalse(player.finished)
            with self.assertRaises(replay_service.ReplayError):
                player.spectator_view()
            self.assertEqual(player.view_for(0)["meta"]["viewer"], 0)      # 玩家视角照常可看

    def test_the_cli_reports_the_verdict(self):
        controller = play(7, ai_players=(0, 1))
        cli = load_tool("replay_cli")
        with tempfile.TemporaryDirectory() as folder:
            replay, save = Path(folder) / "r.json", Path(folder) / "s.json"
            replay_service.export(registry(), controller.engine, replay)
            save_service.save(registry(), controller.engine, save)
            for args, verdict in (([str(replay)], "回放合格"), (["--save", str(save)], "存档合格")):
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    code = cli.main(args)
                self.assertEqual((code, verdict in buffer.getvalue()), (0, True))
            replay.write_text("{}", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main([str(replay)]), 1)


class TestHundredAiGames(unittest.TestCase):
    def test_100_games_finish_within_12_rounds_without_illegal_commands(self):
        if str(ROOT / "tools") not in sys.path:
            sys.path.insert(0, str(ROOT / "tools"))
        batch = importlib.import_module("ai_batch")          # 子进程按这个名字导入，所以不按文件加载
        workers = max(1, min(4, (os.cpu_count() or 2) // 2))
        rows = batch.run_games(list(range(1, 101)), workers)
        self.assertEqual([r["seed"] for r in rows], list(range(1, 101)))
        self.assertEqual([r["illegal_attempts"] for r in rows if r["illegal_attempts"]], [])
        self.assertEqual([r["capped"] for r in rows if r["capped"]], [])
        self.assertLessEqual(max(r["rounds"] for r in rows), 12)
        self.assertTrue(all(r["winner"] in ("P0", "P1", "draw") and 0 < r["commands"] for r in rows))
        summary = batch.summarize(rows)
        print("\nT36 汇总：", summary)
        with tempfile.TemporaryDirectory() as folder:
            lines = batch.write_csv(rows, Path(folder) / "batch.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual((len(lines), lines[0].split(",")[:6]), (101, list(batch.COLUMNS[:6])))
        self.assertEqual(lines[0].split(","), list(batch.COLUMNS))                      # 表头没有重复、没有漏
        for row in rows:                                                                 # 规格书 §15 的统计
            for side in ("p0", "p1"):
                kinds = dict(part.split(":") for part in row[side + "_ap_by_kind"].split(";") if part)
                self.assertEqual(row[side + "_ap"], sum(int(value) for value in kinds.values()))
                self.assertGreater(row[side + "_ap"], 0)
                self.assertTrue(all(isinstance(row[side + "_" + key], int) and row[side + "_" + key] >= 0
                                    for key in ("items", "fragments", "rifts", "traps", "eviolites")))
                self.assertEqual(row[side + "_augments"].count("|") + 1 if row[side + "_augments"] else 0, row[side + "_augmented"])


if __name__ == "__main__":
    unittest.main()
