"""界面截图：把主窗口在几个关键状态下的样子存成 PNG，用来核对布局（任务 4.3）。

用法（工程根目录下）：
    python tools/ui_snapshot.py                               # 1600×900，存到 snapshots/
    python tools/ui_snapshot.py --out snapshots_small --size 1280x720 --seed 7

生成的图：menu、handoff、draft、deploy、battle_select、handbook（展开情报手册的对局屏）、battle_target、battle_confirm、
augment、result、replay、replay_middle。
人类座位由规则 AI 代下命令；选单位、点按钮、点格子、悬停、按 Esc 都发真实的鼠标 / 键盘事件，
所以截到的就是对局时实际会看到的界面。事件直接交给控件（不移动系统鼠标）；有显示器时窗口默认
不在屏幕上显示（``--show`` 才显示），截图与屏幕上看到的渲染一致。
"""

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import Qt, QTimer  # noqa: E402
from PyQt5.QtWidgets import QApplication, QMessageBox  # noqa: E402

from nexus.ai.rule_agent import RuleAgent  # noqa: E402
from nexus.app.match_controller import ControllerState as S  # noqa: E402
from nexus.core.constants import manhattan  # noqa: E402
from nexus.core.data.registry import DataRegistry  # noqa: E402
from nexus.presentation import events  # noqa: E402
from nexus.presentation.app import ensure_app  # noqa: E402
from nexus.presentation.main_window import MainWindow  # noqa: E402
from nexus.presentation.settings import Settings  # noqa: E402


class Snapper(object):
    """驱动主窗口走过几个状态并截图。"""

    def __init__(self, window, out):
        self.window, self.out, self.script = window, Path(out), RuleAgent()
        self.notices = []
        self.answered = []                  # 截过并作答过的选择框标题
        self.choice_tries = 0               # 这一次选择已经试着弹了几次选择框
        window.notify = lambda *args: self.notices.append(args[-1])
        window.ask = lambda *args, **kwargs: QMessageBox.Discard     # 关窗口时选"不保存"

    # ------------------------------------------------------------------ 驱动
    def pump(self, seconds=0.05):
        app, end = ensure_app(), time.time() + seconds
        while True:
            app.processEvents()
            if time.time() >= end:
                return
            time.sleep(0.005)

    def until(self, predicate, limit=120.0):
        end = time.time() + limit
        while time.time() < end:
            self.pump(0.01)
            if predicate():
                return True
        return False

    def human(self):
        """人类座位走一步：能提交就提交（规则 AI 代下），要确认交接 / 播报就确认。
        遇到强化 / 裂隙的选择框时让它真的弹出来（界面走的是和真人一样的路）：先约好来截图并作答，
        再推进事件——选择框里跑着一个嵌套的事件循环，不先约好的话这一步就回不来了。"""
        controller, battle = self.window.controller, self.window.battle
        if controller.state == S.PRESENTING:
            self.window.presented()
        elif controller.state == S.HANDOFF:
            self.window.handoff_confirmed()
        elif controller.state == S.ACTING:
            if battle.choice_pending and self.choice_tries < 4:
                self.choice_tries += 1
                QTimer.singleShot(300, self._answer_modal)
                self.pump(0.05)                      # 选择框要到下一轮事件循环才弹出
                return
            self.window.submit(self.script.decide(controller.context()))
            self.choice_tries = 0

    def _answer_modal(self):
        """选择框开着：截它一张，然后选第一个不需要指定单位的候选并确定。"""
        dialog = next((w for w in QApplication.topLevelWidgets() if w.isVisible() and w.isModal()), None)
        if dialog is None or not hasattr(dialog, "rows"):
            return                                   # 窗口不在屏幕上显示时 activeModalWidget() 为空，所以这样找
        for row in dialog.rows:
            dialog.select_row(row.index)
            if dialog.selected() is not None:
                break
        self.save(dialog.grab(), "augment")
        self.answered.append(dialog.windowTitle())
        self.choice_tries = 0
        dialog.accept()

    def play_until(self, predicate, limit=6000):
        for _step in range(limit):
            if predicate():
                return True
            self.human()
        return predicate()

    def in_phase(self, phase):
        controller = self.window.controller
        return controller.state == S.ACTING and controller.engine.state.phase.name == phase

    # ------------------------------------------------------------------ 截图
    def save(self, pixmap, name):
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / ("%s.png" % name)
        pixmap.save(str(path))
        print("  %s" % path)

    def shot(self, name):
        self.pump(0.3)                       # 等布局、滚动条这些连环更新停下来再截
        self.save(self.window.grab(), name)


def hotseat_scenes(snap, seed):
    """热座一局的开局：交接遮罩 → 选秀 → 部署 → 对局屏的选单位 / 选目标 / 确认气泡 → 强化选择框。"""
    window, controller = snap.window, snap.window.controller
    window.start({"ai_players": [], "intercept": [True, True], "seed": seed, "audience": None, "scenario": 0})
    snap.shot("handoff")
    window.handoff_confirmed()
    snap.until(lambda: controller.state == S.ACTING)
    draft = window.draft
    cards = [card for card in draft.cards if card.pickable]
    events.click(cards[len(cards) // 2], cards[len(cards) // 2].rect().center())
    snap.shot("draft")
    snap.play_until(lambda: snap.in_phase("DEPLOY"))
    deploy = window.deploy
    starts = list(controller.view()["deploy"]["start_tiles"])
    board = deploy.board
    events.click(board, events.center(board.tile_rect(starts[len(starts) // 2])))
    deploy.units.setCurrentRow(0)
    snap.pump(0.05)
    limit = int(controller.view()["deploy"]["ambush_max_distance"])
    spot = next(t for t in starts if t != deploy.start and manhattan(t, deploy.start) <= limit
                and board.model.unit_at(t) is None)
    events.click(board, events.center(board.tile_rect(spot)))
    snap.shot("deploy")
    events.click(deploy.confirm, deploy.confirm.rect().center())
    snap.play_until(lambda: snap.in_phase("ACTION"))
    battle = window.battle
    view = controller.view()
    unit = next(u for u in view["own_units"] if u["life"] == "ACTIVE" and u["position"] is not None)
    events.click(battle.board, events.center(battle.board.tile_rect(unit["position"])))
    snap.shot("battle_select")
    events.click(battle.hud.handbook, battle.hud.handbook.rect().center())      # 顶栏的"情报手册"：展开手册截一张
    snap.shot("handbook")
    events.click(battle.hud.handbook, battle.hud.handbook.rect().center())
    snap.pump(0.3)                      # 收起手册后棋盘要变回原来的宽度：等布局稳定了再算格子在哪里
    move = battle.action_bar.findChild(type(battle.action_bar.end), "action_move")
    if move is not None:
        events.click(move, move.rect().center())
    if battle.targeting_tiles():
        where = events.center(battle.board.tile_rect(battle.targeting_tiles()[len(battle.targeting_tiles()) // 2]))
        events.hover(battle.board, where)
        snap.shot("battle_target")
        events.click(battle.board, where)
        snap.shot("battle_confirm")
        events.key(battle.bubble, Qt.Key_Escape)
    # 下到本方面对第一次强化三选一（第 2 轮开始），截下选择框
    snap.play_until(lambda: bool(snap.answered) or controller.engine.state.round >= 4)


def endgame_scenes(snap, seed):
    """AI 对 AI 下完一局：结算屏与全知回放。"""
    window = snap.window
    window.start({"ai_players": [0, 1], "intercept": [True, True], "seed": seed, "audience": 0, "scenario": 0})
    if not snap.until(lambda: window.controller.state == S.FINISHED):
        raise SystemExit("对局没有结束：%s" % window.controller.state)
    snap.shot("result")
    window.spectate_replay()
    snap.shot("replay")
    window.replay.show_step(max(0, window.replay.last // 2))
    snap.shot("replay_middle")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="PokéNexus 界面截图")
    parser.add_argument("--out", default="snapshots", help="输出目录（默认 snapshots/）")
    parser.add_argument("--size", default="1600x900", help="窗口大小，如 1280x720")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--show", action="store_true", help="把窗口真的显示在屏幕上（默认不显示）")
    args = parser.parse_args(argv)
    width, height = (int(part) for part in args.size.lower().split("x"))
    app = ensure_app()
    platform = app.platformName()
    settings = Settings({"animations": False, "fast_handoff": True, "developer_menu": True, "ai_delay_ms": 0})
    scratch = Path(args.out) / "scratch"
    window = MainWindow(DataRegistry.load(), settings, schedule=lambda _ms, callback: QTimer.singleShot(0, callback),
                        save_dir=scratch / "saves", replay_dir=scratch / "replays")
    window.setAttribute(Qt.WA_DontShowOnScreen, platform != "offscreen" and not args.show)
    window.resize(width, height)
    window.show()
    snap = Snapper(window, Path(args.out))
    snap.shot("menu")
    hotseat_scenes(snap, args.seed)
    endgame_scenes(snap, args.seed)
    print("平台 %s · 窗口 %dx%d · 强化选择框 %s · 提示框 %s" % (
        platform, window.width(), window.height(), snap.answered or "没有遇到", snap.notices or "无"))
    window.close()
    app.processEvents()
    return 0 if not snap.notices else 1


if __name__ == "__main__":
    raise SystemExit(main())
