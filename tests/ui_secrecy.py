"""T35 的核对器：热座对局每走一步，核对一遍"屏上只有当前这位玩家自己该看到的东西"。

挂在 ``PathBot.watch``（或 ``UiBot.watch``）上；断言失败就直接让测试失败。
"""

import ast
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QDialog, QWidget

from nexus.app.match_controller import ControllerState as S
from nexus.presentation import theme
from nexus import presentation
from nexus.presentation.view_model import get_registry
from tests.ui_helpers import MainWindow, widget_texts


def private_strings(view: Dict[str, Any]) -> Set[str]:
    """一份投影里只属于这位玩家的文字：手牌名、他选到的暗牌、摆在他面前的强化候选与裂隙候选。"""
    out = set(card["name"] for card in view["you"]["hand"])
    if view["augment"] is not None:
        out.update(candidate["name"] for candidate in view["augment"]["candidates"])
    if view["draft"] is not None:
        out.update(slot["name"] for slot in view["draft"]["slots"]
                   if slot["owner"] == view["meta"]["viewer"] and not slot["is_open"])
    if view["pending"] is not None and view["pending"]["kind"] != "momentum_move":
        augments = get_registry().augments
        out.update(augments[augment_id].name for augment_id in view["pending"]["context"]["candidates"]
                   if augment_id in augments)
    return out


def _string_literal(node):
    """字符串字面量的文字（否则 ``None``）：3.7 把它解析成 ``ast.Str``，3.8 起是 ``ast.Constant``
    （同 ``tools/lint_source.py`` 的 ``string_literal``）。"""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    return node.s if type(node).__name__ == "Str" else None


def static_vocabulary() -> str:
    """界面源码里写死的全部文字，连成一个大字符串。私有名字如果同时是这些固定用词里的词，就不能拿它当泄露的
    证据：比如卡牌「进化石」的名字，也是单位面板里"进化石或碎片"这句说明里的词。"""
    global _VOCABULARY
    if _VOCABULARY is None:
        root = Path(presentation.__file__).parent
        parts = []
        for path in sorted(root.rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                text = _string_literal(node)
                if text:
                    parts.append(text)
        _VOCABULARY = "\n".join(parts)
    return _VOCABULARY


def leaked_names(names: Set[str], view: Dict[str, Any], on_screen: str) -> list:
    """``names``（另一位玩家的私有文字）里，当前这位玩家的屏上不该有、却有了的那些。

    "不该有"= 它不出现在这位玩家自己的投影里：投影的 JSON 里没有直接写，也没有哪个同名的规则定义
    （弃牌堆里的牌、技能、强化……）只以 ID 出现在投影里——界面上显示的是它们的名字。
    """
    text = json.dumps(view, ensure_ascii=False, sort_keys=True)
    rules = get_registry()
    leaked = []
    for name in sorted(names):
        if name not in on_screen or name in static_vocabulary():
            continue
        if name in text:
            continue
        known = any('"%s"' % key in text and entry.name == name
                    for table in (rules.cards, rules.skills, rules.augments, rules.fusions, rules.species)
                    for key, entry in table.items())
        if not known:
            leaked.append(name)
    return leaked


_VOCABULARY = None  # type: Optional[str]

#: 屏上文字里允许出现的英文词：面板缩写（ATK / ARM / MOV）、按键名、程序名。其余的英文都该是中文
ALLOWED_WORDS = frozenset(("ATK", "ARM", "MOV", "Esc", "Enter", "Nexus", "Pok"))
_WORD = re.compile(r"[A-Za-z][A-Za-z_]{2,}")
_TAG = re.compile(r"<[^>]+>")


def raw_keys(text: str) -> List[str]:
    """``text`` 里像"内部名字"的英文词（三个字母以上，可以带下划线），富文本标记去掉之后再找。
    界面上写给人看的名字都该是中文：冒出 ``close_combat``、``FIGHTING`` 这样的词，说明哪里把投影里的键
    或枚举名直接写出来了。"""
    return sorted(set(_WORD.findall(_TAG.sub("", text))) - ALLOWED_WORDS)


class SecrecyWatch(object):
    """交接的时候（HANDOFF）：
    - 控制器没有观看者：没有投影、没有事件、没有可提交的命令、没有待揭示的暗牌
    - 遮罩盖满整个窗口、压在各屏之上，窗口标题回到 "PokéNexus"
    - 各屏控件里的文字与一个从没下过棋的窗口一字不差：上一位的手牌、情报、暗格标记、日志都不在了，
      用过的选择框也已经销毁

    平时：
    - 另一位玩家的私有文字（他的手牌、他选到的暗牌、他面前的候选）只要不在我自己的投影里，就不能出现在屏上
    - 我自己的手牌名确实在屏上，我刚选到的暗牌确实只向我本人揭示——不然上面那几条"没有了"什么也说明不了

    ``stats`` 记下核对过的次数，测试用它确认这些核对真的发生过。
    """

    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.pristine = self.screen_texts()             # 开局之前：各屏还是从没显示过对局的样子
        self.hidden = {0: set(), 1: set()}  # type: Dict[int, Set[str]]   # 每位玩家选到的暗牌
        self.stats = {"steps": 0, "handoffs": 0, "reveals": 0, "hand_on_screen": 0, "others_private_checked": 0,
                      "private_strings": 0}

    def screen_texts(self) -> Counter:
        """对局相关的各屏（选秀、部署、对局、结算、回放）里的全部文字。主菜单与交接遮罩不在内。"""
        out = []
        for screen in self.window.game_screens + (self.window.result, self.window.replay):
            out += widget_texts(screen)
        return Counter(out)

    def __call__(self) -> None:
        window, controller = self.window, self.window.controller
        state = controller.state
        if state in (S.FINISHED, S.IDLE):
            return                                     # 结算屏是全知的：双方的东西本来就该摆出来
        self.stats["steps"] += 1
        if controller.reveal is not None:
            self.hidden[int(controller.viewer)].add(str(controller.reveal["name"]))
        if state == S.HANDOFF:
            self.stats["handoffs"] += 1
            self._check_handoff()
            return
        view = controller.view()
        if view is not None:
            self._check_private(view)

    # ------------------------------------------------------------------ 内部
    def _check_handoff(self) -> None:
        window, controller = self.window, self.window.controller
        assert (controller.viewer, controller.view(), controller.options(), controller.events, controller.reveal) == (
            None, None, [], [], None), "交接期间控制器不该有任何一方的数据"
        assert window.overlay.isVisible(), "交接遮罩没有显示"
        assert window.overlay.geometry() == window.stack.rect(), "交接遮罩没有盖满整个窗口"
        stacked = [child for child in window.stack.children() if isinstance(child, QWidget)]
        assert stacked[-1] is window.overlay, "交接遮罩没有压在各屏之上"
        image = window.grab().toImage()                 # 把整个窗口画下来看：遮罩不透明，没有露出下面的画面
        spots = [(0.08, 0.08), (0.5, 0.08), (0.92, 0.08), (0.08, 0.5), (0.92, 0.5), (0.08, 0.92), (0.5, 0.92),
                 (0.92, 0.92)]
        shown = [(int(image.width() * fx), int(image.height() * fy)) for fx, fy in spots]
        assert all(image.pixelColor(x, y) == QColor(theme.BG) for x, y in shown), "交接遮罩是透明的或没盖严"
        assert window.windowTitle() == window.TITLE, "交接期间窗口标题里还有对局信息：%s" % window.windowTitle()
        assert (window.battle.view, window.draft.view, window.deploy.view) == (None, None, None)
        for screen in window.game_screens:
            assert screen.log.toPlainText() == "", "交接之后日志还在：%r" % screen.log.toPlainText()[:80]
        assert window.battle.hand.buttons() == [], "交接之后手牌按钮还在"
        assert window.battle.handbook.summary.text() == "", "交接之后情报手册里还留着上一位玩家的情报"
        assert (window.battle.board.model.tiles, window.battle.board.model.units) == ([], []), "交接之后板面还在"
        assert window.findChildren(QDialog) == [], "用过的选择框还留在控件树里"
        now = self.screen_texts()
        assert now == self.pristine, "交接之后屏上留着上一位的信息。多出来：%s；少了：%s" % (
            dict(now - self.pristine), dict(self.pristine - now))

    def _check_private(self, view: Dict[str, Any]) -> None:
        window, controller = self.window, self.window.controller
        engine = controller.engine
        viewer = int(view["meta"]["viewer"])
        theirs = private_strings(engine.view_for(1 - viewer)) | self.hidden[1 - viewer]
        on_screen = "\n".join(self.screen_texts())
        leaked = leaked_names(theirs, view, on_screen)
        assert leaked == [], "轮到 %d 看，屏上却出现了另一位玩家的私有信息：%s" % (viewer, leaked)
        foreign = raw_keys(on_screen)
        assert foreign == [], "屏上出现了内部名字（那里该是中文）：%s" % foreign
        self.stats["others_private_checked"] += 1
        self.stats["private_strings"] += len(theirs)
        hand = [card["name"] for card in view["you"]["hand"]]
        if hand and window.current_screen() is window.battle:
            missing = [name for name in hand if name not in on_screen]
            assert missing == [], "玩家 %d 自己的手牌没有显示出来：%s" % (viewer, missing)
            self.stats["hand_on_screen"] += 1
        if controller.reveal is not None:
            name = str(controller.reveal["name"])
            theirs_view = json.dumps(engine.view_for(1 - viewer), ensure_ascii=False)
            assert name in on_screen, "刚选中的暗牌没有向本人揭示"
            assert name not in theirs_view, "暗牌的身份出现在了另一位玩家的投影里"
            self.stats["reveals"] += 1
