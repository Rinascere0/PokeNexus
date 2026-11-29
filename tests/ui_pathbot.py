"""规则 AI 出主意、界面来执行的脚本（T35 / T40 用）。

``PathBot`` 不替人类做任何决定：每到人类要行动的时候，先问规则 AI 该提交哪一条合法命令，再**只在界面上**
找到能提交同一条命令的操作路径——点哪只单位、按哪个按钮（行动栏 / 单位面板上的技能 / 手牌区的牌）、
点哪一格、在选择框里选哪一项、回车确认。

它验证两件事：
- 引擎给出的每一条合法命令，界面上都有一条操作路径能提交它（找不到的记在 ``unreachable`` 里）
- 界面提交上去的正是 AI 选的那一条，一条不多一条不少：整局走完后的状态与不开界面、直接交给控制器完全相同
"""

from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QCheckBox, QPushButton

from nexus.ai.rule_agent import RuleAgent
from nexus.core.actions import CommandOption, GameAction
from nexus.core.enums import ActionKind as Kind
from nexus.presentation import events
from nexus.presentation.screens.choice_dialogs import AugmentDialog, is_skip, units_of
from nexus.presentation.targeting import BOARD_KINDS, group_of, target_tile
from tests.helpers import CuriousAgent  # noqa: F401   # 出主意的人可以是"少见行动优先"的 CuriousAgent
from tests.ui_helpers import MainWindow, UiBot, modal, press

CARD_KINDS = (Kind.PLAY_CARD, Kind.LEARN, Kind.DISCARD_FOR_ENERGY)


def stable(action: GameAction) -> Dict[str, Any]:
    """一条命令的"内容"：去掉提交时才填上的行动者与版本号。"""
    data = action.to_dict()
    data["actor_player"] = data["expected_revision"] = None
    return data


class Unreachable(Exception):
    """界面上找不到提交这条命令的操作路径。"""


class PathBot(UiBot):
    def __init__(self, window: MainWindow, brain=None) -> None:
        UiBot.__init__(self, window)
        self.brain = brain if brain is not None else RuleAgent()
        self.want = None  # type: Optional[CommandOption]   # 要提交的那条合法命令
        self.steps = []  # type: List[Callable[[], None]]   # 还没执行完的操作步骤，每一步执行一个
        self.pick_index = 0                                 # 选择框里要选第几项
        self.planned = []  # type: List[Dict[str, Any]]     # AI 依次决定的命令
        self.submitted = []  # type: List[Dict[str, Any]]   # 界面依次提交上去的命令
        self.entries = set()  # type: Set[str]              # 走过哪些入口
        self.dialogs = set()  # type: Set[str]              # 答过哪些选择框
        self.kinds = set()  # type: Set[str]                # 提交过哪些类型的命令
        self.unreachable = []  # type: List[str]
        controller = window.controller
        original = controller.submit

        def record(action: GameAction):
            self.submitted.append(stable(action))
            self.want, self.steps = None, []
            return original(action)

        controller.submit = record  # type: ignore[assignment]

    # ------------------------------------------------------------------ 定计划
    def plan(self) -> None:
        """问规则 AI 这一步做什么，记下要提交的命令与界面上的操作路径。"""
        window = self.window
        decision = self.brain.decide(window.controller.context())
        want = next((o for o in window.controller.options() if o.action == decision), None)
        if want is None:
            raise AssertionError("规则 AI 给出的命令不在合法命令里：%r" % (decision,))
        self.want = want
        self.planned.append(stable(want.action))
        self.kinds.add(want.action.kind.name)
        screen = window.current_screen()
        if screen is not window.battle or want.action.kind == Kind.CHOOSE:
            return                              # 选秀、部署由 draft() / deploy() 按 want 去点；选择框由 answer_modal 作答
        action, steps = want.action, []
        if action.unit_id is not None:
            steps.append(lambda: self._select_unit(action.unit_id))
        entry = self._entry(want)
        group = self._group(want, entry)
        listed = group                             # 按下按钮之后，选择框里列出的命令
        if action.kind in BOARD_KINDS and target_tile(want) is not None:
            # 同一格有好几条合法命令时，点了这一格还会再弹一个选择框，列的是落在这一格上的那几条
            same_tile = [o for o in group if target_tile(o) == target_tile(want)]
            listed = same_tile if len(same_tile) > 1 else group
        self.pick_index = [id(o) for o in listed].index(id(want))
        steps.append(lambda: self._press(entry, want))
        if action.kind in BOARD_KINDS:
            steps.append(lambda: self._click_target(want))
        steps.append(lambda: self._confirm(want))
        self.steps = steps

    def _entry(self, want: CommandOption) -> str:
        """从哪里进入这条命令：行动栏的按钮；技能也可以点单位面板上的技能，用卡的也可以点手牌区里的那张牌。
        同一条命令有几个入口时轮换着走，好把每个入口都走到（那个入口当下没有可点的按钮时退回行动栏）。"""
        action = want.action
        even = int(self.window.battle.view["meta"]["revision"]) % 2 == 0
        if action.kind == Kind.SKILL and even:
            return "panel_skill"
        if action.kind in CARD_KINDS and action.card_instance_id is not None and not even:
            return "hand_card"
        return "bar"

    def _group(self, want: CommandOption, entry: str) -> List[CommandOption]:
        """按这个入口点下去之后，选择框里列出的命令（与界面的归并方式相同）。"""
        options, action = self.window.battle.options, want.action
        if entry == "hand_card":
            return [o for o in options if o.action.card_instance_id == action.card_instance_id and o.action.kind in CARD_KINDS]
        return group_of(options, action.kind, action.unit_id, action.skill_id if action.kind == Kind.SKILL else None)

    # ------------------------------------------------------------------ 对局屏：一步步执行
    def battle(self) -> None:
        battle = self.window.battle
        if not battle.interactive or battle.view is None:
            return
        if self.want is None:
            self.plan()
        if self.want.action.kind == Kind.CHOOSE:
            self._choice()
        elif self.steps:
            try:
                self.steps.pop(0)()
            except Unreachable as exc:
                self._give_up(exc)
        else:
            self._give_up(Unreachable("确认之后界面没有提交"))

    def _select_unit(self, unit_id: int) -> None:
        battle = self.window.battle
        if battle.selected == unit_id:
            return
        unit = next((u for u in battle.board.model.units if u.unit_id == unit_id), None)
        if unit is None or unit.position is None:
            raise Unreachable("单位 %d 不在棋盘上，点不到" % unit_id)
        events.click(battle.board, events.center(battle.board.tile_rect(unit.position)))
        if battle.selected != unit_id:
            raise Unreachable("点了单位 %d 所在的格子，没有选中它" % unit_id)

    def _press(self, entry: str, want: CommandOption) -> None:
        """按入口说的去点：首选那个轮到的入口，它当下没有可点的按钮（比如单位面板上还没列出这个技能）
        就退回行动栏里的按钮。"""
        battle, action = self.window.battle, want.action
        tries = []  # type: List[Tuple[str, Optional[QPushButton]]]
        if entry == "panel_skill":
            tries.append(("panel_skill", battle.unit_panel.findChild(QPushButton, "skill_%s" % action.skill_id)))
        elif entry == "hand_card":
            tries.append(("hand_card", battle.hand.findChild(QPushButton, "card_%d" % action.card_instance_id)))
        if action.kind == Kind.END:
            tries.append(("bar:end", battle.action_bar.end))
        else:
            name = "action_%s%s" % (action.kind.name.lower(), "_" + action.skill_id if action.kind == Kind.SKILL else "")
            tries.append(("bar:" + action.kind.name.lower(),
                          next((b for b, owner in battle.action_bar.buttons()
                                if b.objectName() == name and owner == action.unit_id), None)))
        for used, button in tries:
            if button is not None and button.isEnabled():
                press(button)
                self.entries.add(used)
                return
        raise Unreachable("界面上没有可以点的「%s」按钮" % (action.kind.name.lower()))

    def _click_target(self, want: CommandOption) -> None:
        battle = self.window.battle
        if battle.targeting is None:
            return                                      # 不用点格（自身 / 周围技能）：直接进了确认气泡
        tile = target_tile(want)
        if tile is None or battle.targeting.option_at(tile) is None:
            raise Unreachable("选目标时棋盘上没有可点的 %s 格" % tile)
        point = events.center(battle.board.tile_rect(tile))
        events.hover(battle.board, point)
        events.click(battle.board, point)

    def _confirm(self, want: CommandOption) -> None:
        battle = self.window.battle
        if battle.pending is None:
            raise Unreachable("没有弹出确认气泡")
        if stable(battle.pending.action) != stable(want.action):
            raise Unreachable("气泡里的是另一条命令：%s（要提交的是 %s）" % (
                battle.pending.action.kind.name, want.action.kind.name))
        events.key(battle.bubble, Qt.Key_Return)

    def _choice(self) -> None:
        """战斗惯性的免费移动要点格或按"跳过"，再过确认气泡；强化 / 裂隙的选择框会自己弹出来，由 answer_modal 作答。"""
        battle, want = self.window.battle, self.want
        action = want.action
        if action.route != "momentum":
            if battle.choice_button.isVisible():        # 上一次选择框没带回命令：点按钮重新打开
                press(battle.choice_button)
            return
        if is_skip(want):
            if not battle.choice_button.isVisible():
                raise Unreachable("没有「跳过免费移动」按钮")
            press(battle.choice_button)
        else:
            tile = int(action.choice_ids[0])
            if tile not in battle.momentum:
                raise Unreachable("战斗惯性能移到的格里没有 %d" % tile)
            events.click(battle.board, events.center(battle.board.tile_rect(tile)))
        self._confirm(want)

    def _give_up(self, exc: Unreachable) -> None:
        """界面上走不通：记下来，放弃未提交的选择，把这条命令直接交给主窗口，让对局继续走下去。"""
        self._note_unreachable(str(exc))
        self.window.battle.cancel()
        self.steps = []
        self.window.submit(self.want.action)

    def answer_modal(self) -> None:
        """选择框开着：按 want 选候选项、勾单位、选第几项，再确定。"""
        dialog = modal()
        if dialog is None:
            return
        self.dialogs.add(dialog.objectName())
        if self.want is None:
            self.plan()                                 # 选择框在上一步的事件循环里就自己弹出来了
        want, ids = self.want, list(self.want.action.choice_ids)
        if isinstance(dialog, AugmentDialog):
            if ids == ["skip"]:
                press(dialog.findChild(QPushButton, "augment_skip"))
                return
            wanted = dict((str(candidate["id"]), index) for index, candidate in enumerate(dialog.candidates))
            if str(ids[0]) not in wanted:
                self._note_unreachable("选择框的候选里没有 %s" % ids[0])
                self._any_answer(dialog)
            else:
                dialog.select_row(wanted[str(ids[0])])
                designated = set(units_of(want))
                for check in dialog.findChildren(QCheckBox):
                    check.setChecked(int(check.objectName()[len("augment_unit_"):]) in designated)
                if dialog.selected() is None or stable(dialog.selected().action) != stable(want.action):
                    self._note_unreachable("选择框里选不出这条命令")
                    self._any_answer(dialog)
            dialog.accept()
        else:
            dialog.listing.setCurrentRow(self.pick_index)
            dialog.accept()

    def _any_answer(self, dialog: AugmentDialog) -> None:
        """（只在没有走通时用到）选一个能让对话框关掉的答案。"""
        for index in range(len(dialog.rows)):
            dialog.select_row(index)
            for check in dialog.findChildren(QCheckBox):
                check.setChecked(True)
                if dialog.selected() is not None:
                    return

    def _note_unreachable(self, why: str) -> None:
        self.unreachable.append("%s：%s" % (self.want.action.kind.name, why))

    # ------------------------------------------------------------------ 选秀屏、部署屏：同样按 want 去点
    def draft(self) -> None:
        draft = self.window.draft
        if self.want is None:
            self.plan()
        slot = int(self.want.action.payload["slot"])
        try:
            if draft.selected != slot:
                if not draft.cards[slot].pickable:
                    raise Unreachable("选秀屏上第 %d 张卡不能点" % (slot + 1))
                events.click(draft.cards[slot], draft.cards[slot].rect().center())
            if draft.selected != slot or not draft.confirm.isEnabled():
                raise Unreachable("选秀屏上选了第 %d 张卡，「就选这张」还是不能点" % (slot + 1))
            press(draft.confirm)
        except Unreachable as exc:
            self._give_up(exc)

    def deploy(self) -> None:
        """部署的三步：起点、潜伏伙伴、它的位置，最后确认；每一步先核对这一格 / 这一行在界面上点得到。"""
        deploy = self.window.deploy
        if self.want is None:
            self.plan()
        payload = self.want.action.payload
        start, unit, tile = int(payload["initial_tile"]), int(payload["ambush_unit_id"]), int(payload["ambush_tile"])
        try:
            if deploy.start is None:
                if start not in deploy.board.highlights:
                    raise Unreachable("部署屏上点不了起点 %d" % start)
                events.click(deploy.board, events.center(deploy.board.tile_rect(start)))
            elif deploy.unit is None:
                row = next((i for i in range(deploy.units.count())
                            if int(deploy.units.item(i).data(Qt.UserRole)) == unit), None)
                if row is None:
                    raise Unreachable("部署屏的列表里没有单位 %d" % unit)
                events.click(deploy.units.viewport(), deploy.units.visualItemRect(deploy.units.item(row)).center())
            elif deploy.tile is None:
                if tile not in deploy.board.highlights:
                    raise Unreachable("部署屏上点不了潜伏伙伴的位置 %d" % tile)
                events.click(deploy.board, events.center(deploy.board.tile_rect(tile)))
            else:
                if not deploy.confirm.isEnabled():
                    raise Unreachable("三步都点了，「确认部署」还是不能点")
                press(deploy.confirm)
        except Unreachable as exc:
            self._give_up(exc)
