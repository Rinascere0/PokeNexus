"""动画（设计 06 §6）：按顺序把一批 ViewerEvent 演出来。

规则状态在命令提交时已经更新，棋盘一上来画的就是结果；动画只是把"发生了什么"演一遍：
- 移动：精灵沿路径逐格滑动
- 攻击：施法格飘出技能名，覆盖格闪一下，受击处飘伤害数字
- 治疗 / 护盾 / EP / 成长：绿色、蓝色、黄色的飘字
- 击倒 / 激活 / 拾取 / 控制：相应文字
- 轮次、宣言、天气、终局：棋盘中央的横幅

设置里关掉动画时立即结束。动画与显示时间不参与规则结果，也不参与哈希。
"""

from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from . import theme
from ..core.events import ViewerEvent
from .board.board_view import BoardView
from .view_model import STATUS_NAMES, BoardModel, get_registry, side_name

Step = Tuple[str, int, Callable[[bool], None]]      # (名称, 时长毫秒, 动作(是否演示))

MOVE_MS = 130          # 每滑一格
TEXT_MS = 340          # 每条飘字
BANNER_MS = 1000       # 横幅
FLASH_MS = 260         # 攻击覆盖格闪烁
MAX_TOTAL_MS = 7000    # 一批事件最多演示这么久，超出则等比压缩

WEATHER_NAMES = {"none": "天气消散", "rain": "开始下雨", "sun": "天晴了"}
FIELD_NAMES = {"fire": "燃起火焰", "wet": "变得潮湿", "grass": "长出草场", "smoke": "烟雾弥漫", "ice": "结出冰面"}


def unit_key(ref: Any) -> Optional[str]:
    """事件里的单位引用：己方是单位 ID，敌方是令牌。转成界面内部用的键。"""
    if isinstance(ref, int):
        return "own:%d" % ref
    if isinstance(ref, str):
        return "enemy:%s" % ref
    return None


class Animator(QObject):
    finished = pyqtSignal()

    def __init__(self, board: BoardView, parent=None) -> None:
        super().__init__(parent)
        self.board = board
        self.enabled = True
        self.speed = 1.0
        self._queue = []  # type: List[Step]
        self._index = 0
        self._running = False
        self._saved = {}  # type: Dict[int, str]        # 闪烁前的高亮，闪完还原
        self._slide = None  # type: Optional[Tuple[str, List[int], int]]
        self._elapsed = 0
        self._scale = 1.0
        self._banner_up = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)
        self._slide_timer = QTimer(self)
        self._slide_timer.setInterval(30)
        self._slide_timer.timeout.connect(self._slide_tick)

    @property
    def busy(self) -> bool:
        return self._running

    # ------------------------------------------------------------------ 规划
    def plan(self, events: List[ViewerEvent], before: BoardModel) -> List[Step]:
        """把一批事件翻译成视觉步骤。``before`` 是这条命令之前的板面：击倒的单位已经不在现在的板面上了，
        只能从那里知道它倒在哪里。"""
        steps = []  # type: List[Step]
        board = self.board

        def tile_of(ref: Any) -> Optional[int]:
            key = unit_key(ref)
            if key is None:
                return None
            unit = board.model.unit_by_key(key) or before.unit_by_key(key)
            return unit.position if unit is not None else None

        def text(tile: Optional[int], message: str, color: str = theme.FLOAT_INFO) -> None:
            steps.append(("text", TEXT_MS, lambda _show, t=tile, m=message, c=color: board.add_floater(t, m, c)
                          if t is not None else None))

        def banner(message: str) -> None:
            steps.append(("banner", BANNER_MS, lambda show, m=message: board.set_banner(m if show else None)))

        def slide(key: str, path: List[int]) -> None:
            steps.append(("slide", MOVE_MS * max(1, len(path) - 1), lambda show, k=key, p=path: self._start_slide(k, p)
                          if show else None))

        def flash(tiles: List[int]) -> None:
            steps.append(("flash", FLASH_MS, lambda show, ts=tiles: self._flash(ts) if show else None))

        for event in events:
            kind, data = event.kind, event.data
            if kind == "moved":
                key = unit_key(data.get("unit_id"))
                path = [int(t) for t in data.get("path") or []]
                if key is not None and len(path) >= 2:
                    slide(key, path)
            elif kind == "attack_launched":
                element = data.get("element")
                tiles = [int(t) for t in data.get("tiles") or []]
                if element:
                    steps.append(("fx", FLASH_MS, lambda show, e=element, ts=tiles, k=unit_key(data.get("unit_id")):
                                  self._launch_fx(e, k, ts) if show else None))
                else:
                    flash(tiles)
                text(int(data["origin"]) if data.get("origin") is not None else None, "「%s」" % data.get("name", ""))
            elif kind == "damage":
                amount = int(data.get("damage") or 0)
                if amount > 0:
                    text(tile_of(data.get("target")), "−%d" % amount, theme.FLOAT_DAMAGE)
                elif data.get("guarded"):
                    text(tile_of(data.get("target")), "守住", theme.FLOAT_SHIELD)
                elif data.get("immune"):
                    text(tile_of(data.get("target")), "免疫", theme.FLOAT_SHIELD)
            elif kind == "hp_changed" and data.get("heal"):
                text(tile_of(data.get("unit_id")), "+%d" % int(data["amount"]), theme.FLOAT_HEAL)
            elif kind == "shield_gained":
                text(tile_of(data.get("unit_id")), "+%d 护盾" % int(data["amount"]), theme.FLOAT_SHIELD)
            elif kind == "ep_restored":
                text(tile_of(data.get("unit_id")), "+%d EP" % int(data["amount"]), theme.FLOAT_SHIELD)
            elif kind in ("xp_gained", "rp_gained"):
                text(tile_of(data.get("unit_id")), "+%d %s" % (int(data["amount"]), kind[:2].upper()))
            elif kind == "status_applied":
                text(tile_of(data.get("unit_id")), STATUS_NAMES.get(str(data.get("status")), "异常"), "#ff9fbe")
            elif kind == "unit_knocked_out":
                text(tile_of(data.get("unit_id")), "击倒", theme.FLOAT_DAMAGE)
            elif kind == "unit_awakened":
                text(int(data["tile"]) if data.get("tile") is not None else None, "激活！", theme.FLOAT_HEAL)
            elif kind == "item_gained":
                card = get_registry().cards.get(str(data.get("card")))
                text(int(data["tile"]) if data.get("tile") is not None else None,
                     "获得 " + (card.name if card else "道具"))
            elif kind == "fragment_gained":
                text(int(data["tile"]) if data.get("tile") is not None else None, "+%d 碎片" % int(data["amount"]))
            elif kind == "rift_opened":
                text(int(data["tile"]) if data.get("tile") is not None else None, "发现裂隙！")
            elif kind == "trap_triggered":
                text(tile_of(data.get("unit_id")), "陷阱！", theme.FLOAT_DAMAGE)
            elif kind in ("claim_set", "claim_lost", "cp_gained"):
                tile = int(data["tile"]) if data.get("tile") is not None else None
                who = side_name(data.get("player"))
                text(tile, {"claim_set": "%s 控制" % who, "claim_lost": "%s 失控" % who,
                            "cp_gained": "%s +CP" % who}[kind], theme.SIDE_COLOR.get(data.get("player"), theme.ACCENT))
            elif kind == "weather_changed":
                banner(WEATHER_NAMES.get(str(data.get("weather")), "天气变化"))
            elif kind == "field_created":
                text(int(data["tile"]) if data.get("tile") is not None else None,
                     FIELD_NAMES.get(str(data.get("field")), "场地"), "#cfe3ff")
            elif kind in ("round_started", "round_ended"):
                banner("第 %s 轮%s" % (data.get("round"), "开始" if kind == "round_started" else "结束"))
            elif kind == "declaration_made":
                banner("%s 宣言" % side_name(data.get("player")))
            elif kind == "declaration_completed":
                banner("%s 完成仪式" % side_name(data.get("player")))
            elif kind == "declaration_cancelled":
                banner("%s 的宣言失效" % side_name(data.get("player")))
            elif kind == "game_finished":
                banner(event.text)
            elif kind in ("scouted", "explored", "tile_cleared", "trap_identified", "trap_disarmed"):
                word = {"scouted": "侦察", "explored": "探索", "tile_cleared": "清理",
                        "trap_identified": "危险", "trap_disarmed": "拆除"}[kind]
                text(int(data["tile"]) if data.get("tile") is not None else None, word)
        return steps

    # ------------------------------------------------------------------ 播放
    def play(self, events: List[ViewerEvent], before: BoardModel) -> None:
        """演示一批事件；结束时发 ``finished``。动画关闭时不演示，只留下飘字并立刻结束。"""
        self._reset()
        self._queue = self.plan(events, before)
        self._running = True
        if not self.enabled:
            for name, _ms, action in self._queue:
                action(name == "text")               # 伤害数字、拾取……照常飘出来；滑动 / 横幅不演
            self._finish()
            return
        total = sum(ms for _name, ms, _action in self._queue)
        self._scale = min(1.0, MAX_TOTAL_MS / float(total)) if total else 1.0
        self._index = 0
        self._next()

    def abort(self) -> None:
        """不声不响地丢下正在演示的这一批（清屏、换观看者时用）：不发 ``finished``。"""
        self._reset()

    def skip(self) -> None:
        """"跳过"按钮：立即结束正在演示的这一批——清空队列并照常发出 ``finished``。
        正因为没有在演示时才不发。不改变任何规则结果。"""
        running = self._running
        self._reset()
        if running:
            self._finish()

    def _reset(self) -> None:
        self._timer.stop()
        self._slide_timer.stop()
        self._slide = None
        self._restore()
        self.board.slide("", None, 0.0)
        self.board.set_banner(None)
        self._banner_up = False
        self._queue, self._index, self._running = [], 0, False

    def _next(self) -> None:
        if self._banner_up:
            self.board.set_banner(None)   # 横幅只停留自己那一步的时间
            self._banner_up = False
        if self._index >= len(self._queue):
            self._finish()
            return
        name, ms, action = self._queue[self._index]
        self._index += 1
        action(True)
        self._banner_up = (name == "banner")
        if name == "slide":
            return                       # _start_slide 结束时自己接着调用 _next
        self._timer.start(int(ms * self._scale / self.speed))

    def _finish(self) -> None:
        self._running = False
        self.finished.emit()

    def _launch_fx(self, element: str, start_key: Optional[str], tiles: List[int]) -> None:
        """属性特效图从施法者飞到覆盖的最后一格。"""
        pixmap = self.board.assets.fx(element, int(self.board.cell_size() * 0.7))
        if pixmap is None or not tiles:
            return
        start = self.board.unit_center(start_key) if start_key else self.board.rect().center()
        self.board.launch_fx(pixmap, start, self.board.tile_rect(tiles[-1]).center())

    def _start_slide(self, key: str, path: List[int]) -> None:
        self._slide = (key, path, MOVE_MS * max(1, len(path) - 1))
        self._elapsed = 0
        self.board.slide(key, path, 0.0)
        self._slide_timer.start()

    def _slide_tick(self) -> None:
        key, path, total = self._slide  # type: ignore[misc]
        self._elapsed += self._slide_timer.interval()
        progress = min(1.0, self._elapsed / float(total * self._scale / self.speed))
        self.board.slide(key, path, progress)
        if progress >= 1.0:
            self._slide_timer.stop()
            self._slide = None
            self.board.slide("", None, 0.0)
            self._next()

    def _flash(self, tiles: List[int]) -> None:
        """攻击覆盖的格闪一下（强袭、反击），闪完还原原来的高亮。"""
        self._saved = dict((t, self.board.highlights.get(t, "")) for t in tiles if t in self.board.highlights)
        self.board.set_highlights(dict(list(self.board.highlights.items()) + [(t, "target") for t in tiles]))
        QTimer.singleShot(int(FLASH_MS * self._scale / self.speed), self._restore)

    def _restore(self) -> None:
        if not self._saved:
            return
        highlights = dict(self.board.highlights)
        for tile, previous in self._saved.items():
            if previous:
                highlights[tile] = previous
            else:
                highlights.pop(tile, None)
        self._saved = {}
        self.board.set_highlights(highlights)
