"""主窗口（设计 06 §1、§4）：一个 QStackedWidget 承载各屏，交接遮罩盖在整窗上。

主窗口是界面与对局控制器之间的黏合层：
- 控制器状态一变就 ``refresh()``：决定显示哪一屏，把观看者的投影与合法命令交给它
- HANDOFF：先把每一屏 ``clear()``（上一位玩家的手牌、情报、日志都不能留在屏上）、清空窗口标题，
  再显示交接遮罩
- 各屏只发出 GameAction，主窗口原样转交 ``MatchController.submit``
- 轮到 AI 时唤醒 ``AgentRunner``；播报结束、交接确认也都回到 ``refresh``

主窗口自己不接触真值，只有两处例外，都是规则允许的：对局结束后的全知视图（结算屏），
以及开发菜单里的全图调试（正式对战里这条路是关着的）。

两种运行方式。独立运行（``run.py``）：窗口就是整个应用，``app.py`` 给 ``QApplication`` 设样式表和调色板，
存档、回放、设置在工程根目录下。嵌在别的程序里（``embedded=True``，比如 Pokemon_Battle_Env 的大厅把它放在
一页上）：不碰 ``QApplication``，样式表和调色板只设在这个窗口上；素材目录（``assets``）和运行期目录
（``data_root``）由宿主给；主菜单上的"退出"是"返回大厅"（``leave`` 信号）；宿主关闭时调 ``shutdown()``。
"""

from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import QDialog, QMainWindow, QMessageBox, QStackedWidget

from .. import __version__
from ..ai.base import IGameAgent
from ..ai.rule_agent import RuleAgent
from ..app import replay_service, save_service
from ..app.agents import AgentRunner, qt_schedule
from ..app.match_controller import ControllerState as S
from ..app.match_controller import MatchController
from ..app.paths import Dirs
from ..core.actions import GameAction
from ..core.data.registry import DataRegistry
from . import theme
from .assets import AssetStore
from .screens.battle_screen import BattleScreen
from .screens.deploy_screen import DeployScreen
from .screens.dialogs import LoadSaveDialog, NewGameDialog, SettingsDialog, run_modal
from .screens.draft_screen import DraftScreen
from .screens.handoff_screen import HandoffOverlay
from .screens.main_menu import MainMenuScreen
from .screens.replay_screen import ReplayScreen
from .screens.result_screen import ResultScreen
from .settings import Settings
from .view_model import side_name

PHASE_TITLES = {"DRAFT": "选秀", "DEPLOY": "部署"}


class MainWindow(QMainWindow):
    TITLE = "PokéNexus"
    MINIMUM_SIZE = (1180, 700)            # 独立运行时的最小窗口
    EMBEDDED_MINIMUM = (1130, 700)       # 嵌在大厅的一页里时的最小尺寸：大厅 1440×900、侧栏展开时那一页放得下

    leave = pyqtSignal()                  # 内嵌时点了主菜单上的"返回大厅"

    def __init__(self, registry: DataRegistry, settings: Optional[Settings] = None,
                 agent_factory: Callable[[], IGameAgent] = RuleAgent, schedule=qt_schedule,
                 save_dir=None, replay_dir=None, parent=None, *, data_root=None, embedded: bool = False,
                 assets: Optional[AssetStore] = None) -> None:
        """``save_dir`` / ``replay_dir``：存档和回放写到哪；``data_root``：一个运行期目录（``Dirs``），
        存档、回放和设置都在它之下——两者都没给就是独立运行的默认（工程根目录下）。
        ``embedded``：嵌在宿主的一页里，见模块说明。``assets``：素材仓的目录或一个 ``AssetStore``。"""
        super().__init__(parent)
        self.registry = registry
        dirs = Dirs(data_root) if data_root is not None else None
        if settings is None and dirs is not None:
            settings = Settings.load(dirs.settings)       # 宿主给了目录就从那里读设置，不从工程根目录
        self.settings = settings if settings is not None else Settings()
        if dirs is not None and self.settings.path is None:
            self.settings.path = dirs.settings       # 宿主给了目录：设置也归那里（调用方没有另指一个文件的话）
        self.save_dir = Path(save_dir) if save_dir is not None else (
            dirs.saves if dirs is not None else save_service.SAVE_DIR)
        self.replay_dir = Path(replay_dir) if replay_dir is not None else (
            dirs.replays if dirs is not None else replay_service.REPLAY_DIR)
        self.embedded = bool(embedded)
        if assets is None:
            assets = AssetStore()
        elif not isinstance(assets, AssetStore):
            assets = AssetStore(shared=assets)
        self.assets = assets
        self.controller = MatchController(registry, agent_factory)
        self.runner = AgentRunner(self.controller, schedule=schedule, after_step=self.refresh)
        # 给用户看的两个提示框。测试里换掉，免得弹模态框把测试卡住
        self.notify = QMessageBox.warning  # type: Callable[..., int]
        self.ask = QMessageBox.question  # type: Callable[..., int]
        self._refreshing = False
        self._dirty = False
        self._shown = None  # type: Optional[Tuple[str, Optional[int], int, bool]]
        self._shown_screen = None                                 # ``_shown`` 描述的是哪一屏
        self._debug = False
        self._last_replay = None  # type: Optional[Tuple[Path, int]]   # (最近导出的回放, 导出时的 revision)
        self._build()
        self.apply_settings()
        self.setWindowTitle(self.TITLE)
        self.resize(1600, 900)
        self.setMinimumSize(*(self.EMBEDDED_MINIMUM if self.embedded else self.MINIMUM_SIZE))
        if self.embedded:
            # 应用的样式表和调色板是宿主的：这个游戏的样子只设在自己的窗口上（子控件和以它为父的对话框都从这里取）
            self.setStyleSheet(theme.stylesheet())
            self.setPalette(theme.palette())
            self.menu.set_leave_text("返回大厅")
        self.refresh()                     # 一开窗就把主菜单的状态摆正（"继续对局"要看有没有存档）

    def _build(self) -> None:
        self.stack = QStackedWidget()
        self.stack.setObjectName("screens")
        self.setCentralWidget(self.stack)
        self.menu = MainMenuScreen(self.assets)
        self.draft = DraftScreen(self.assets)
        self.deploy = DeployScreen(self.assets)
        self.battle = BattleScreen(self.assets)
        self.result = ResultScreen(self.assets)
        self.replay = ReplayScreen(self.assets)
        self.game_screens = (self.draft, self.deploy, self.battle)
        for screen in (self.menu,) + self.game_screens + (self.result, self.replay):
            self.stack.addWidget(screen)
        self.overlay = HandoffOverlay(self.stack)        # 盖在整个窗口内容之上的交接遮罩
        self.menu.newGame.connect(self.new_game_dialog)
        self.menu.loadGame.connect(self.load_dialog)
        self.menu.replay.connect(self.open_replay_dialog)
        self.menu.settings.connect(self.settings_dialog)
        if self.embedded:
            self.menu.quit.connect(self.leave)           # "返回大厅"：回不回、回到哪是宿主的事
        else:
            self.menu.quit.connect(self.close)
        for screen in self.game_screens:
            screen.submitRequested.connect(self.submit)
            screen.presentationDone.connect(self.presented)
        self.overlay.confirmed.connect(self.handoff_confirmed)
        self.battle.settingsRequested.connect(self.settings_dialog)
        self.battle.saveRequested.connect(lambda: self.save_game())
        self.battle.exportRequested.connect(lambda: self.export_replay())
        self.battle.debugToggled.connect(self.set_debug)
        self.result.againRequested.connect(self.new_game_dialog)
        self.result.saveReplayRequested.connect(lambda: self.export_replay(True))
        self.result.spectateRequested.connect(self.spectate_replay)
        self.result.menuRequested.connect(self.to_menu)
        self.replay.menuRequested.connect(self.to_menu)
        self.menu.set_version("版本 %s" % __version__)
        self.stack.setCurrentWidget(self.menu)

    # ------------------------------------------------------------------ 尺寸
    def fit_to_screen(self) -> None:
        """窗口不要大过屏幕（1280×720 的屏幕上也完整可用）。"""
        available = self.screen().availableGeometry()
        self.resize(min(1600, available.width() - 40), min(900, available.height() - 60))

    def resizeEvent(self, _event) -> None:  # type: ignore[override]
        self.overlay.setGeometry(self.stack.rect())
        self.overlay.raise_()

    # ------------------------------------------------------------------ 刷新
    def refresh(self) -> None:
        """控制器状态变了：把界面更新到最新。刷新途中又发生变化的，循环到稳定为止；
        同一份界面不会被重复设置（不打断玩家正在进行的选目标）。"""
        if self._refreshing:
            self._dirty = True
            return
        self._refreshing = True
        try:
            while True:
                self._dirty = False
                self._refresh_once()
                if not self._dirty:
                    break
        finally:
            self._refreshing = False
        QTimer.singleShot(0, self.runner.wake)         # 下一次事件循环再叫 AI：不在刷新的调用栈里递归

    def _refresh_once(self) -> None:
        controller = self.controller
        state = controller.state
        if state == S.HANDOFF:
            self._wipe()
            self.overlay.show_handoff(controller.handoff_to, controller.handoff_reveal)
            return
        self.overlay.hide()
        if state == S.IDLE:
            self._show(self.menu)
            self.menu.set_has_saves(bool(save_service.list_saves(self.save_dir)))
            self.setWindowTitle(self.TITLE)
            return
        view = controller.view()
        if state == S.FINISHED:
            self._shown, self._shown_screen = None, None
            self.result.set_view(controller.spectator_view())
            self._show(self.result)
            self.setWindowTitle("%s · 对局结束" % self.TITLE)
            return
        if view is None:                                 # AI 对 AI 而没有人坐在观众席
            self._shown, self._shown_screen = None, None
            self.battle.clear()
            self.battle.set_notice("AI 对战中……")
            self._show(self.battle)
        else:
            screen = self._screen_for(str(view["meta"]["phase"]))
            interactive = state == S.ACTING
            key = (state, controller.viewer, int(view["meta"]["revision"]), interactive)
            if key != self._shown or screen is not self._shown_screen:
                self._shown, self._shown_screen = key, screen
                screen.set_view(view, controller.options(), interactive)
                if state == S.PRESENTING:
                    screen.present(controller.events, controller.reveal)
            if screen is self.battle:
                self.battle.set_notice(self._notice(state))
                self.battle.set_debug_view(controller.debug_view() if self._debug else None)
            self._show(screen)
        self._title(view)

    def _screen_for(self, phase: str):
        return self.game_screens[0] if phase == "DRAFT" else (
            self.game_screens[1] if phase == "DEPLOY" else self.battle)

    def _show(self, screen) -> None:
        """切到某一屏。离开的那一屏如果带着对局数据，顺手清掉：控件树里不留别的观看者的信息。"""
        current = self.stack.currentWidget()
        if current is not screen and current in self.game_screens:
            current.clear()
            if current is self._shown_screen:
                self._shown, self._shown_screen = None, None
        self.stack.setCurrentWidget(screen)

    def _wipe(self) -> None:
        """换观看者之前：每一屏都清空，窗口标题也清空。遮罩上只有一句话，不含任何一方的数据。"""
        for screen in self.game_screens:
            screen.clear()
        self._shown, self._shown_screen = None, None
        self.setWindowTitle(self.TITLE)

    def _notice(self, state: str) -> str:
        engine = self.controller.engine
        if state == S.AI_TURN and engine is not None:
            return "%s（AI）思考中……" % side_name(engine.state.active_player)
        if state == S.PRESENTING:
            return "正在播报……"
        if state == S.ACTING:
            return "轮到你行动"
        return ""

    def _title(self, view: Optional[Dict[str, Any]]) -> None:
        text = self.TITLE
        if view is not None:
            phase = view["meta"]["phase"]
            text += " · " + PHASE_TITLES.get(phase, "第 %d 轮" % int(view["meta"]["round"]))
        if self.settings.developer_menu and self.controller.engine is not None:
            text += " · seed %d" % int(self.controller.engine.state.seed)   # seed 只在开发模式下显示
        self.setWindowTitle(text)

    def current_screen(self):
        return self.stack.currentWidget()

    def status(self, text: str) -> None:
        self.statusBar().showMessage(text, 10000)

    # ------------------------------------------------------------------ 对局流程
    def submit(self, action: GameAction) -> None:
        """界面提交了一条命令。界面只发合法命令，所以被拒绝只可能是状态已经变了。"""
        if self.controller.state != S.ACTING:
            return
        result = self.controller.submit(action)
        if not result.accepted:
            self.status("这条命令现在不能执行（%s），界面已经刷新" % result.error_code)
            self._shown, self._shown_screen = None, None     # 让对局屏重新接受输入
        self.refresh()

    def presented(self) -> None:
        """某一屏播报完了。"""
        if self.controller.state == S.PRESENTING:
            self.controller.presentation_done()
        self.refresh()

    def handoff_confirmed(self) -> None:
        if self.controller.state == S.HANDOFF:
            self.controller.confirm_handoff()
        self.refresh()

    def new_game_dialog(self) -> None:
        dialog = NewGameDialog(self.settings, self)
        if run_modal(dialog) == QDialog.Accepted:
            self.start(dialog.setup())

    def start(self, setup: Dict[str, Any]) -> None:
        """按新对局对话框的结果开局。``setup`` 的键：``ai_players``、``intercept``、``seed``、``audience``；
        开发菜单的"测试场景"另有 ``scenario``（先让 AI 双方走到第 N 轮，再按选定的模式接着下）。"""
        ai_players = [int(p) for p in setup["ai_players"]]
        intercept = [bool(flag) for flag in setup["intercept"]]
        seed, audience, scenario = int(setup["seed"]), setup.get("audience"), int(setup.get("scenario") or 0)
        self.controller.close()
        self._wipe()
        self._last_replay = None
        self.result.clear()
        if scenario > 0:
            self.controller.new_game(seed, ai_players=(0, 1), intercept_enabled=intercept)
            while self.controller.state != S.FINISHED and self.controller.engine.state.round < scenario:
                if self.controller.state == S.AI_TURN:
                    self.controller.ai_step()
                else:
                    self.controller.presentation_done()
            self.controller.attach(self.controller.engine, ai_players, audience=audience)
        else:
            self.controller.new_game(seed, ai_players=ai_players, intercept_enabled=intercept, audience=audience)
        self.refresh()

    def load_dialog(self) -> None:
        dialog = LoadSaveDialog(self.save_dir, self)
        path = dialog.chosen() if run_modal(dialog) == QDialog.Accepted else None
        if path is not None:
            self.load_game(path)

    def load_game(self, path) -> bool:
        """读一份存档并接着下。读不了（版本、规则集、哈希不对）时提示原因，不动磁盘上的任何文件。"""
        try:
            loaded = save_service.load(self.registry, path)
        except save_service.SaveError as exc:
            self.notify(self, "读不了这份存档", str(exc))
            return False
        self.controller.close()
        self._wipe()
        self._last_replay = None
        self.result.clear()
        settings = loaded.settings
        self.controller.attach(loaded.engine, settings.get("ai_players") or [], audience=settings.get("audience"))
        self.refresh()
        return True

    def save_game(self, path=None, quiet: bool = False) -> Optional[Path]:
        """保存到 ``saves/``（文件名带时间与 seed，不覆盖已有存档）。没有对局时返回 None。
        ``quiet``：不弹框、不写状态栏（宿主正在关的时候）。"""
        engine = self.controller.engine
        if engine is None:
            return None
        target = Path(path) if path is not None else save_service.default_path(self.save_dir, engine.state.seed)
        try:
            written = save_service.save(self.registry, engine, target, self.controller.settings())
        except (save_service.SaveError, OSError) as exc:
            if not quiet:
                self.notify(self, "保存失败", str(exc))
            return None
        if not quiet:
            self.status("已保存到 saves 目录。存档包含双方的完整状态（含隐藏信息），只在本机保存，不是防作弊机制。")
        return written

    # ------------------------------------------------------------------ 回放
    def export_replay(self, to_result: bool = False, path=None) -> Optional[Path]:
        """把到目前为止的对局导出成回放文件（``replays/``）。``to_result``：结果写在结算屏上，
        否则写在状态栏。返回回放路径。"""
        engine = self.controller.engine
        if engine is None:
            return None
        target = Path(path) if path is not None else replay_service.new_replay_path(self.replay_dir, engine.state.seed)
        try:
            written = replay_service.export(self.registry, engine, target)
        except (replay_service.ReplayError, save_service.SaveError, OSError) as exc:
            self.notify(self, "导出失败", str(exc))
            return None
        self._last_replay = (written, int(engine.state.revision))
        text = "回放已保存。想再看的话，用主菜单的「回放」打开。"
        if to_result:
            self.result.note.setText(text)
        else:
            self.status(text)
        return written

    def spectate_replay(self) -> None:
        """结算屏的"全知回放"：最近导出的那份不是当前这个最终局面，就先导出一份，再在全知视角下打开。"""
        engine = self.controller.engine
        last = self._last_replay
        if engine is not None and (last is None or last[1] != int(engine.state.revision) or not last[0].is_file()):
            self.export_replay(to_result=True)
        if self._last_replay is not None:
            self.open_replay(self._last_replay[0], omniscient=True)

    def open_replay_dialog(self) -> None:
        """主菜单的"回放"：从 ``replays/`` 里挑一份。"""
        dialog = LoadSaveDialog(self.replay_dir, self, kind="replay")
        path = dialog.chosen() if run_modal(dialog) == QDialog.Accepted else None
        if path is not None:
            self.open_replay(path)

    def open_replay(self, path, omniscient: bool = False) -> bool:
        """打开一份回放文件（先由回放服务逐步校验哈希；对不上就提示原因）。"""
        try:
            player = replay_service.ReplayPlayer.load(self.registry, path)
        except (replay_service.ReplayError, save_service.SaveError) as exc:
            self.notify(self, "打不开这份回放", str(exc))
            return False
        self._wipe()
        self.replay.load(player, omniscient)
        self._show(self.replay)
        self.setWindowTitle("%s · 回放%s" % (self.TITLE, "（全知）" if self.replay.omniscient else ""))
        return True

    def to_menu(self) -> None:
        self.controller.close()
        self._wipe()
        self.replay.clear()
        self.result.clear()
        self.refresh()

    # ------------------------------------------------------------------ 设置与开发菜单
    def settings_dialog(self) -> None:
        run_modal(SettingsDialog(self.settings, self))
        self.apply_settings()
        self.refresh()

    def apply_settings(self) -> None:
        settings = self.settings
        self.controller.fast_handoff = settings.fast_handoff
        self.controller.developer = settings.developer_menu
        self.runner.delay_ms = settings.ai_delay_ms
        for screen in self.game_screens:
            screen.apply_settings(settings)
        self.battle.set_developer(settings.developer_menu)
        if not settings.developer_menu:
            self.battle.debug.setChecked(False)          # 全图调试随开发菜单一起关掉

    def set_debug(self, enabled: bool) -> None:
        """全图调试（开发菜单）：在玩家视角的板面上另外标出暗格里的真实内容与隐藏单位的位置。"""
        self._debug = enabled and self.settings.developer_menu
        if self._debug and self.controller.engine is not None:
            self.battle.set_debug_view(self.controller.debug_view())
        else:
            self.battle.set_debug_view(None)

    def shutdown(self) -> None:
        """宿主把它关掉了（内嵌时用，代替 ``closeEvent``）：对局还没结束就先存一份，然后离开这一局。
        不弹任何框——宿主正在关，没有人来答。存不下来时这一局就没了，和"不保存"一样。"""
        if self.controller.state not in (S.IDLE, S.FINISHED):
            self.save_game(quiet=True)
        self.controller.close()

    def closeEvent(self, event) -> None:  # type: ignore[override]
        """对局还没结束就关窗口：问一下要不要先保存。"""
        if self.controller.state not in (S.IDLE, S.FINISHED):
            answer = self.ask(self, "对局还没有结束", "退出前要保存吗？不保存的话这一局就没了。",
                              QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
            if answer == QMessageBox.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.Save:
                self.save_game()
        event.accept()
