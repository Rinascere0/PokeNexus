"""界面测试的公用工具：离屏的 QApplication、推进事件循环、收集窗口里的全部文字、建主窗口、只靠点界面的脚本。"""

import os
import time
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

# 必须在建 QApplication 之前设好：全部界面测试走离屏平台；离屏平台没有任何字体，指到系统字体目录
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from PyQt5.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QLabel, QListWidget, QMessageBox,  # noqa: E402
                             QPlainTextEdit, QPushButton, QRadioButton, QTableWidget, QWidget)

from nexus.ai.rule_agent import RuleAgent  # noqa: E402
from nexus.app.match_controller import ControllerState as S  # noqa: E402
from nexus.core.enums import ActionKind  # noqa: E402
from nexus.presentation import events  # noqa: E402
from nexus.presentation.app import ensure_app  # noqa: E402
from nexus.presentation.main_window import MainWindow  # noqa: E402
from nexus.presentation.screens.choice_dialogs import AugmentDialog  # noqa: E402
from nexus.presentation.settings import Settings  # noqa: E402
from tests.helpers import registry  # noqa: E402

APP = ensure_app()
SLOW = 20.0          # 事件循环等待的上限（秒）：正常情况远用不到，卡死时让测试失败而不是永远挂着


def spin(seconds=0.03):
    """推进事件循环一小段时间：0 毫秒定时器（AI 的下一条命令、延迟的布局刷新）都在这期间执行。"""
    end = time.time() + seconds
    while True:
        APP.processEvents()
        if time.time() >= end:
            return
        time.sleep(0.002)


def wait_until(predicate, limit=SLOW) -> bool:
    end = time.time() + limit
    while time.time() < end:
        spin(0.01)
        if predicate():
            return True
    return False


def widget_texts(root: QWidget) -> List[str]:
    """窗口控件树里所有的文字：标签、按钮、列表项、表格单元、日志、下拉框、悬停提示。
    没显示的屏也算——交接之后它们里面同样不能留着上一位的信息。"""
    out = []  # type: List[str]
    for widget in [root] + root.findChildren(QWidget):
        if isinstance(widget, QLabel):
            out.append(widget.text())
        elif isinstance(widget, (QPushButton, QCheckBox, QRadioButton)):
            out.append(widget.text())
        elif isinstance(widget, QListWidget):
            out += [widget.item(index).text() for index in range(widget.count())]
        elif isinstance(widget, QPlainTextEdit):
            out.append(widget.toPlainText())
        elif isinstance(widget, QComboBox):
            out += [widget.itemText(index) for index in range(widget.count())]
        elif isinstance(widget, QTableWidget):
            out += [widget.item(row, column).text() for row in range(widget.rowCount())
                    for column in range(widget.columnCount()) if widget.item(row, column) is not None]
        if widget.toolTip():
            out.append(widget.toolTip())
    return [text for text in out if text]


def modal() -> Optional[QDialog]:
    """现在开着的模态对话框（没有就返回 None）。"""
    return next((w for w in APP.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible() and w.isModal()), None)


def arm_dialog(setup=None, accept: bool = True, delay: int = 30) -> None:
    """约好稍后来回答主窗口弹出的模态对话框：先按 ``setup(dialog)`` 设置它，再点"确定"（``accept=False`` 点"取消"）。
    必须在触发对话框**之前**约好：``exec_`` 会在之后那段事件循环里嵌套运行，等它弹出来再约就晚了。"""
    def answer() -> None:
        dialog = modal()
        if dialog is None:
            return
        if setup is not None:
            setup(dialog)
        if accept:
            dialog.accept()
        else:
            dialog.reject()
    QTimer.singleShot(delay, answer)


def make_window(folder, agent_factory=None, **settings) -> MainWindow:
    """一个显示出来的主窗口：动画关闭、AI 不停顿、存档与回放写进 ``folder``。
    ``agent_factory``：执 AI 一方的决策者（默认是规则 AI）。提示框不弹出来（模态框会把测试卡住），记在
    ``window.notices`` 里。"""
    values = {"animations": False, "ai_delay_ms": 0}
    values.update(settings)
    window = MainWindow(registry(), Settings(values), agent_factory=agent_factory or RuleAgent,
                        schedule=lambda _ms, callback: QTimer.singleShot(0, callback),
                        save_dir=Path(folder) / "saves", replay_dir=Path(folder) / "replays")
    window.notices = []  # type: List[str]
    window.notify = lambda *args: window.notices.append(str(args[-1]))     # type: ignore[assignment]
    window.ask = lambda *args, **kwargs: QMessageBox.Discard                # type: ignore[assignment]
    window.resize(1600, 900)
    window.show()
    spin()
    return window


def press(button: QPushButton) -> None:
    events.click(button, button.rect().center())


def action_key(name: str) -> str:
    """行动栏按钮名 → 行动类型：``action_skill_flamethrower`` → ``action_skill``，``action_move_explore`` 原样。"""
    for kind in ActionKind:
        prefix = "action_" + kind.name.lower()
        if name == prefix or name.startswith(prefix + "_"):
            return prefix
    return name


class UiBot(object):
    """只靠鼠标和键盘替人类玩家操作界面的脚本。它不读引擎，只看界面自己摆出来的状态。

    选秀点第一张能选的卡；部署按高亮点起点、点列表第一行、点确认；对局里——
    - 默认：整局做一次"点单位 → 移动 → 确认"，每轮"结束轮次"；必须做的选择照做
    - ``thorough=True``：每轮把己方每只单位行动栏里的按钮、每一张手牌都按一遍（要选目标就点第一格，
      确认气泡就回车，选择框选第一项），全按过了再"结束轮次"

    对局屏的选择框是模态的，会在 ``step()`` 的事件循环里自己弹出来并嵌套运行：所以脚本挂着一个定时器，
    有模态框开着就来答。``coverage`` 记下它按过、答过哪些东西（给测试断言）；``watch`` 是每一步之后
    调用的回调（测试在里面核对界面）。"""

    SELECT = "select"          # ``tried`` 里"点选过这只单位"的记号

    def __init__(self, window: MainWindow, thorough: bool = False) -> None:
        self.window = window
        self.thorough = thorough
        self.pace = 0.03                  # 每一步推进事件循环的时间（秒）
        self.tried = set()                # type: Set[Tuple[Optional[int], str]]   # 这一轮已经按过的 (单位 ID, 按钮名)
        self.turn = None                  # type: Optional[Tuple[Optional[int], int]]   # 上面这份是哪一轮的
        self.coverage = set()             # type: Set[str]
        self.watch = None                 # type: Optional[Callable[[], None]]
        self.moves = 0
        self.timer = QTimer(window)       # 有模态框开着就来答
        self.timer.setInterval(15)
        self.timer.timeout.connect(self.answer_modal)
        self.timer.start()

    def step(self) -> bool:
        """走一步；对局结束（或已经不在对局里）返回 False。"""
        window, controller = self.window, self.window.controller
        state = controller.state
        if state in (S.FINISHED, S.IDLE):
            self.timer.stop()
            return False
        screen = window.current_screen()
        if state == S.PRESENTING:
            if screen is window.draft and window.draft.reveal_ok.isVisible():
                press(window.draft.reveal_ok)                # "你选中了…"只给本人看：他点了才交接
            else:
                window.presented()                          # 动画关闭时对局屏本来就会自己结束
        elif state == S.HANDOFF:
            events.key(window.overlay.button, Qt.Key_Space)  # 遮罩上：空格 = 我准备好了
        elif state != S.ACTING:
            pass                                          # AI 在行动：等它（事件循环里的定时器会往下推）
        elif screen is window.draft:
            self.draft()
        elif screen is window.deploy:
            self.deploy()
        else:
            self.battle()
        spin(self.pace)
        if self.watch is not None:
            self.watch()
        return True

    def play(self, limit: int = 20000) -> int:
        """一直走到对局结束，返回走的步数。"""
        steps = 0
        while self.step():
            steps += 1
            if steps >= limit:
                raise AssertionError("界面脚本在 %d 步内没有把对局走完（状态 %s）" % (limit, self.window.controller.state))
        return steps

    def draft(self) -> None:
        draft = self.window.draft
        card = next((c for c in draft.cards if c.pickable), None)
        if card is not None and draft.selected is None:
            events.click(card, card.rect().center())
        press(draft.confirm)

    def deploy(self) -> None:
        deploy = self.window.deploy
        kind = deploy.board.highlights
        if deploy.start is None or (deploy.unit is not None and deploy.tile is None):
            tile = next((t for t, k in kind.items() if k == "deploy"), None)
            if tile is not None:
                events.click(deploy.board, events.center(deploy.board.tile_rect(tile)))
        elif deploy.unit is None:
            events.click(deploy.units.viewport(), QPoint(20, 10))      # 列表的第一行
        else:
            press(deploy.confirm)

    def battle(self) -> None:
        battle = self.window.battle
        if not battle.interactive or battle.view is None:
            return
        turn = (battle.viewer, int(battle.view["meta"]["round"]))
        if turn != self.turn:
            self.turn, self.tried = turn, set()
        if battle.choice_pending:                           # 强化 / 裂隙的选择框会自己弹出来（模态，由定时器作答）
            if battle.choice_button.isVisible():            # 上一次选择框没带回命令：点按钮重新打开
                press(battle.choice_button)
        elif battle.pending is not None:                    # 确认气泡：回车
            events.key(battle.bubble, Qt.Key_Return)
        elif battle.momentum:                               # 战斗惯性的免费移动：跳过
            self.coverage.add("momentum_skip")
            press(battle.choice_button)
        elif battle.targeting is not None:                  # 正在选目标：悬停看预览，再点第一格
            self.target_first_tile()
        elif self.thorough:
            self.act()
        else:
            self.simple()

    def simple(self) -> None:
        """整局先做一次"选单位 → 移动 → 确认"，把选目标的整条路走一遍；之后每轮直接结束轮次。"""
        battle = self.window.battle
        if self.moves:
            press(battle.action_bar.end)                    # 结束轮次（还有 AP 时会再问一次，照样回车）
            return
        mine = [u for u in battle.board.model.units if u.owner == battle.viewer and not u.dormant
                and u.unit_id is not None and u.position is not None]
        if not mine:
            press(battle.action_bar.end)
            return
        events.click(battle.board, events.center(battle.board.tile_rect(mine[0].position)))
        move = next((b for b, owner in battle.action_bar.buttons() if b.objectName() == "action_move"), None)
        if move is None:
            press(battle.action_bar.end)
            return
        self.moves += 1
        self.coverage.add("action_move")
        press(move)

    def act(self) -> None:
        """这一轮还没试过的下一个行动：依次点选己方的每只激活单位，按行动栏里它还没按过的按钮；
        然后是每一张手牌、不归属单位的行动（抽卡、宣言……）；都没有了就结束轮次。"""
        battle = self.window.battle
        if battle.selected is not None:
            for button, owner in battle.action_bar.buttons():
                if owner == battle.selected and button.isEnabled() and (owner, button.objectName()) not in self.tried:
                    self.tried.add((owner, button.objectName()))
                    self.coverage.add(action_key(button.objectName()))
                    press(button)
                    return
        mine = [u for u in battle.board.model.units
                if u.owner == battle.viewer and not u.dormant and u.unit_id is not None and u.position is not None]
        for unit in mine:
            if (unit.unit_id, self.SELECT) not in self.tried:
                self.tried.add((unit.unit_id, self.SELECT))
                events.click(battle.board, events.center(battle.board.tile_rect(unit.position)))
                return
        for card in battle.hand.buttons():
            if (None, card.objectName()) not in self.tried:
                self.tried.add((None, card.objectName()))
                self.coverage.add("hand_card")
                press(card)                # 手牌区点一张牌：弹出"这张卡怎么用"的选择框（模态，由定时器作答）
                return
        for button, owner in battle.action_bar.buttons():
            if owner is None and button.isEnabled() and (None, button.objectName()) not in self.tried:
                self.tried.add((None, button.objectName()))
                self.coverage.add(button.objectName())
                press(button)
                return
        self.coverage.add("end")
        press(battle.action_bar.end)

    def target_first_tile(self) -> None:
        battle = self.window.battle
        tiles = battle.targeting_tiles()
        if tiles:
            point = events.center(battle.board.tile_rect(tiles[0]))
            events.hover(battle.board, point)
            events.click(battle.board, point)
        else:
            events.click(battle.board, battle.board.rect().center(), button=Qt.RightButton)

    def answer_modal(self) -> None:
        dialog = modal()
        if dialog is None:
            return
        if isinstance(dialog, AugmentDialog):
            self.coverage.add("augment_dialog")
            dialog.select_row(0)
            for check in dialog.findChildren(QCheckBox):      # 要指定单位的强化：勾到够数为止
                check.setChecked(True)
                if dialog.selected() is not None:
                    break
        else:
            self.coverage.add("pick:" + dialog.objectName())
        dialog.accept()
