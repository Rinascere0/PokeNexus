"""网页端的一个对局会话：包着 ``MatchController``，用一个后台线程替界面"按按钮"。

桌面版的事件循环在 Qt 里（定时器唤醒 AI、播报结束、交接确认）；网页版把它们搬到线程里：
- ``AI_TURN``：隔一小会儿替 AI 走一步（延迟让人看清对局在动）；
- ``PRESENTING``：把事件的文字收进当前观看者的战报；只有"刚选中暗牌要向本人揭示"的那一批
  留下来等页面点"知道了"（``present_done``）——与桌面版同一条规矩；
- ``HANDOFF``：等页面确认（``confirm_handoff``）；进入交接时清空战报——上一位玩家的播报不能
  留给下一位，与桌面版 ``clear()`` 同一条规矩。

页面对命令只有一种发言权：``/api/state`` 给它一份带编号的合法命令表（``options``），
它提交编号，会话查表送进 ``controller.submit``。前端永远构造不出命令，也就提交不出不合法的命令；
编号附带 revision，状态一变旧编号就作废。所有 controller 访问都在一把锁里，后台线程与 HTTP
处理线程不会踩到对方。
"""

import random
import threading
from typing import Any, Dict, List, Optional

from ..ai.rule_agent import RuleAgent
from ..core.actions import ActionKind
from ..app.match_controller import ControllerState as S
from ..app.match_controller import MatchController
from ..presentation import battle_text, result_text
from ..presentation.targeting import footprint, target_tile
from ..core.engine.render_util import TYPE_TEXT
from ..presentation.view_model import (MOVEMENT_NAMES, ROLE_NAMES, ROUTE_NAMES, build_board, build_spectator_board,
                                       cost_text, option_detail, option_title, side_name, skill_line, tile_intel_text,
                                       type_text)

#: 后台线程平时的轮询间隔（秒）；AI 两步之间的间隔单独配
TICK_SECONDS = 0.12
#: 开局两阶段的命令：页面只按 ``payload`` 找那一条
_SETUP_KINDS = (ActionKind.DRAFT_PICK, ActionKind.DEPLOY)


class GameSession(object):
    """一局对局的网页会话。线程随会话生、随 ``close()`` 死；``snapshot`` 是页面要的全部数据。"""

    def __init__(self, registry, agent_factory=None, setup: Optional[Dict[str, Any]] = None,
                 ai_delay: float = 0.35) -> None:
        self.registry = registry
        self.controller = MatchController(registry, agent_factory or RuleAgent)
        self.ai_delay = max(0.0, float(ai_delay))
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._log = []  # type: List[str]
        self._drained = False                       # 当前这批播报的文字收进战报了没有
        self._last_state = None  # type: Optional[str]
        self._options_cache = None  # type: Optional[tuple]   # (viewer, revision, 序列化后的命令表)
        self._intel_cache = None  # type: Optional[tuple]     # (viewer, revision, 每格的悬停文字)
        self._board_cache = None  # type: Optional[tuple]     # (viewer, revision, 棋盘模型)
        self._thread = threading.Thread(target=self._loop, name="nexus-web-session", daemon=True)
        if setup is not None:
            self.start(setup)
        self._thread.start()

    # ------------------------------------------------------------------ 生命周期
    def start(self, setup: Dict[str, Any]) -> None:
        """按新对局表单开一局。``mode``：ai（人机）/ hotseat（热座）/ watch（观战）；
        ``human_side``：人机模式下人执哪一方；``seed`` 不给就抽一个。"""
        mode = str(setup.get("mode") or "ai")
        human = int(setup.get("human_side") or 0)
        intercept = bool(setup.get("intercept", True))
        seed = setup.get("seed")
        if seed is None or int(seed) <= 0:
            seed = random.SystemRandom().randrange(1, 2 ** 30)
        ai_players = {"ai": (1 - human,), "hotseat": (), "watch": (0, 1)}.get(mode, (1 - human,))
        with self._lock:
            audience = 0 if mode == "watch" else None
            self.controller.new_game(int(seed), ai_players=ai_players,
                                     intercept_enabled=(intercept, intercept), audience=audience)
            self._log = []
            self._drained = False
            self._options_cache = None
            self._intel_cache = None
            self._board_cache = None
            self._wake.set()

    def close(self) -> None:
        """停掉线程、离开这一局（服务器关掉或换新对局时）。"""
        self._stop = True
        self._wake.set()

    # ------------------------------------------------------------------ 页面的动作
    def submit_option(self, option_id: str, revision: int) -> Dict[str, Any]:
        """提交一份合法命令表里的编号。状态已变（revision 对不上）或表里没有这个编号时报错，
        页面收到错误就重新拉一份状态。"""
        with self._lock:
            if self.controller.state != S.ACTING:
                return {"ok": False, "error": "现在不接受命令（%s）" % self._notice()}
            if int(revision) != int(self.controller.engine.state.revision):
                return {"ok": False, "error": "棋盘已经变了，这一步作废，请重来"}
            options = self.controller.options()
            index = int(option_id)
            if not 0 <= index < len(options):
                return {"ok": False, "error": "没有这份命令（页面过期了），请刷新"}
            result = self.controller.submit(options[index].action)
            if not result.accepted:
                return {"ok": False, "error": "这条命令现在不能执行（%s）" % result.error_code}
            self._wake.set()
            return {"ok": True}

    def present_done(self) -> None:
        """页面在"你选中了…"上点了知道了。"""
        with self._lock:
            if self.controller.state == S.PRESENTING:
                self.controller.presentation_done()
            self._drained = False
            self._wake.set()

    def confirm_handoff(self) -> None:
        """遮罩上点了继续。"""
        with self._lock:
            if self.controller.state == S.HANDOFF:
                self.controller.confirm_handoff()
            self._wake.set()

    # ------------------------------------------------------------------ 后台线程
    def _loop(self) -> None:
        while not self._stop:
            delay = TICK_SECONDS
            with self._lock:
                state = self.controller.state
                if state != self._last_state:
                    self._on_transition(state)
                    self._last_state = state
                if state == S.AI_TURN:
                    try:
                        self.controller.ai_step()
                    except RuntimeError:
                        pass                        # 换了状态（对局结束之类）：下一轮再看
                    delay = max(self.ai_delay, 0.005)   # 不空转：延迟给 0 也留一点节拍
                elif state == S.PRESENTING and not self._drained:
                    self._log.extend(event.text for event in self.controller.events if event.text)
                    self._drained = True
                elif state == S.PRESENTING and self.controller.reveal is None:
                    self.controller.presentation_done()
                    self._drained = False
                    delay = max(self.ai_delay, 0.005)   # 不空转：延迟给 0 也留一点节拍
            self._wake.wait(delay)
            self._wake.clear()

    def _on_transition(self, state: str) -> None:
        if state == S.HANDOFF:
            self._log = []                          # 换观看者：上一位的战报一条不留（同桌面版 clear()）

    def _notice(self) -> str:
        controller, engine = self.controller, self.controller.engine
        if self.controller.state == S.AI_TURN and engine is not None:
            return "%s（AI）思考中……" % side_name(engine.state.active_player)
        if self.controller.state == S.PRESENTING:
            return "正在播报……"
        if self.controller.state == S.ACTING:
            return "轮到你行动"
        return ""

    # ------------------------------------------------------------------ 快照
    def snapshot(self) -> Dict[str, Any]:
        """页面的全部数据：状态、当前观看者的投影、带编号的合法命令表、战报、交接与揭示。"""
        with self._lock:
            controller = self.controller
            data = {"state": controller.state, "viewer": controller.viewer,
                    "log": list(self._log[-300:]), "notice": self._notice()}
            if controller.state == S.HANDOFF:
                data["handoff"] = {"to": controller.handoff_to, "reveal": controller.handoff_reveal}
            view = controller.view()
            if view is not None:
                data["view"] = view
                data["phase"] = str(view["meta"]["phase"])
                data["intel"] = self._intel(view)
                data["board"] = self._board(view)
                data["victory"] = _victory_summary(view)
                data["discard"] = _discard_names(view, self.registry)
                if data["phase"] == "DEPLOY":
                    data["deploy_roster"] = _deploy_roster(view)
            if controller.state == S.ACTING:
                data["options"] = self._options(view)
                data["choices"] = _choice_kind(view)
                if data["choices"] is not None:
                    data["candidates"] = _choice_candidates(view, self.registry)
            if controller.state == S.PRESENTING and controller.reveal is not None:
                data["reveal"] = controller.reveal
                data["await"] = "present_done"
            if controller.state == S.FINISHED and controller.engine is not None:
                spec = controller.spectator_view()
                data["result"] = {"headline": result_text.headline(spec["result"]),
                                  "board": _board_dict(build_spectator_board(spec, self.registry)),
                                  "rosters": [result_text.roster_rows(spec, 0), result_text.roster_rows(spec, 1)]}
                data["seed"] = int(controller.engine.state.seed)
            return data

    # ------------------------------------------------------------------ 序列化（按 revision 缓存）
    def _options(self, view: Dict[str, Any]) -> List[Dict[str, Any]]:
        key = (self.controller.viewer, int(self.controller.engine.state.revision))
        cached = self._options_cache
        if cached is not None and cached[0] == key[0] and cached[1] == key[1]:
            return cached[2]
        table = []
        for index, option in enumerate(self.controller.options()):
            action = option.action
            row = {
                "id": index, "kind": action.kind.name, "unit_id": action.unit_id,
                "skill_id": action.skill_id, "card_instance_id": action.card_instance_id,
                "route": action.route, "choice_ids": list(action.choice_ids),
                "tile": target_tile(option), "path": [int(t) for t in action.path],
                "title": option_title(option, view), "cost": cost_text(option),
                "payload": _plain(action.payload),
            }
            if action.kind not in (_SETUP_KINDS):
                # 选秀与部署有几百条命令，页面只按 payload 找那一条，用不着预览文字与作用范围
                try:
                    row["detail"] = option_detail(option, view)
                except Exception:
                    row["detail"] = row["title"]
                row["footprint"] = [int(t) for t in footprint(option, view)]
                row["bubble"] = battle_text.describe(option, view)
            table.append(row)
        self._options_cache = (key[0], key[1], table)
        return table

    def _intel(self, view: Dict[str, Any]) -> List[str]:
        key = (self.controller.viewer, int(self.controller.engine.state.revision))
        cached = self._intel_cache
        if cached is not None and cached[0] == key[0] and cached[1] == key[1]:
            return cached[2]
        texts = []
        for tile in range(len(view["tiles"])):
            line = tile_intel_text(view, tile)
            extra = battle_text.enemy_lines(view, tile)
            texts.append("　".join([line] + extra) if extra else line)
        self._intel_cache = (key[0], key[1], texts)
        return texts

    def _board(self, view: Dict[str, Any]) -> Dict[str, Any]:
        """棋盘模型（桌面版 ``build_board`` 的产物序列化）：地形、暗格标记、单位与虚影都在里面，
        页面不再自己解读投影里的情报等级。"""
        key = (self.controller.viewer, int(self.controller.engine.state.revision))
        cached = self._board_cache
        if cached is not None and cached[0] == key[0] and cached[1] == key[1]:
            return cached[2]
        model = build_board(view)
        data = _board_dict(model)
        self._board_cache = (key[0], key[1], data)
        return data


def public_names(registry) -> Dict[str, Any]:
    """规则数据的公开名字表（技能、技能说明行、属性、定位、移动方式、卡牌）。
    挂在独立的 ``GET /api/names`` 上，页面启动拉一次，不混进每轮的 ``/api/state``——
    省掉重复传输，也守住 ``/api/state`` 里不出现对局无关的牌名与技能名。"""
    return {
        "skills": dict((key, entry.name) for key, entry in registry.skills.items()),
        "types": dict(TYPE_TEXT),
        "roles": dict(ROLE_NAMES),
        "movement": dict(MOVEMENT_NAMES),
        "cards": dict((key, entry.name) for key, entry in registry.cards.items()),
        "skill_info": dict((key, {"name": entry.name, "line": skill_line({
            "ap": entry.ap, "ep": entry.ep, "shape": entry.shape.name.lower(), "range": entry.range,
            "effects": list(entry.effects), "no_counter": entry.no_counter})})
                           for key, entry in registry.skills.items()),
    }


def _choice_kind(view: Dict[str, Any]) -> Optional[str]:
    """现在有没有等着玩家做的选择：强化三选一（augment）或裂隙（rift）。与对局屏同一套判断。"""
    augment = view["augment"]
    if augment is not None and augment["chosen"] is None:
        return "augment"
    pending = view["pending"]
    if pending is not None and pending["kind"] != "momentum_move":
        return "rift"
    return None


def _choice_candidates(view: Dict[str, Any], registry) -> List[Dict[str, Any]]:
    """等着玩家选的候选（名字与说明）。强化三选一的候选投影里自带；裂隙的候选投影里只有强化 ID，
    名字查规则数据——与桌面版 ``BattleScreen._choice_candidates`` 同一套。"""
    augment = view["augment"]
    if augment is not None and augment["chosen"] is None:
        return [{"id": str(item["id"]), "name": str(item["name"]), "desc": str(item.get("desc") or "")}
                for item in augment["candidates"]]
    pending = view["pending"]
    out = []  # type: List[Dict[str, Any]]
    if pending is not None:
        for augment_id in pending["context"]["candidates"]:
            entry = registry.augments.get(augment_id)
            out.append({"id": str(augment_id), "name": entry.name if entry is not None else str(augment_id),
                        "desc": entry.desc if entry is not None else ""})
    return out


def _discard_names(view: Dict[str, Any], registry) -> List[str]:
    """弃牌堆最近 8 张牌的名字（投影里给的是卡牌 ID；哪些牌算公开由投影决定）。"""
    cards = registry.cards
    return [cards[card_id].name if card_id in cards else str(card_id) for card_id in view["cards"]["discard"][:8]]


def _board_dict(model: Any) -> Dict[str, Any]:
    """``BoardModel`` → 纯 JSON：地形与暗格标记一格一条，单位一条，最后已知位置一组。"""
    tiles = []
    for tile in model.tiles:
        tiles.append({"id": int(tile.id), "terrain": str(tile.terrain), "field": tile.field, "dark": bool(tile.dark),
                      "glyph": str(tile.glyph or ""), "text": str(tile.text or ""), "owner": tile.owner})
    units = []
    for unit in model.units:
        units.append({"key": unit.key, "owner": unit.owner, "species_id": unit.species_id, "name": unit.name,
                      "hp": int(unit.hp), "max_hp": int(unit.max_hp), "shield": int(unit.shield),
                      "ep": int(unit.ep), "max_ep": int(unit.max_ep), "statuses": list(unit.statuses),
                      "dormant": bool(unit.dormant), "known": bool(unit.known), "token": unit.token,
                      "position": unit.position, "types": list(unit.types)})
    return {"tiles": tiles, "units": units,
            "ghosts": [[ghost[0], int(ghost[1]), ghost[2]] for ghost in model.ghosts]}


def _deploy_roster(view: Dict[str, Any]) -> List[Dict[str, Any]]:
    """部署屏右侧的六只伙伴：名字、属性·定位、面板与移动方式（文字在服务端拼好，与桌面版同一套表）。"""
    rows = []
    for unit in view["own_units"]:
        movement = MOVEMENT_NAMES.get(str(unit["movement"]), str(unit["movement"]))
        rows.append({"id": int(unit["id"]), "name": str(unit["name"]),
                     "kind": "%s · %s" % (type_text(list(unit["types"])), ROLE_NAMES.get(str(unit["role"]),
                                                                                    str(unit["role"]))),
                     "line": "HP %d · ATK %d · ARM %d · MOV %d · %s" % (
                         int(unit["hp"]), int(unit["atk"]), int(unit["arm"]), int(unit["mov"]), movement)})
    return rows


def _victory_summary(view: Dict[str, Any]) -> Dict[str, Any]:
    """左栏底部的胜利进度：宣言、遗迹、击倒、RP（己方精确、对方只有公开下界）。"""
    me = int(view["meta"]["viewer"])
    relics = [0, 0]
    for info in view["tiles"]:
        if info["terrain"] == "relic" and info["claim_owner"] in (0, 1):
            relics[int(info["claim_owner"])] += 1
    opponent = view["opponent"]
    rp = {me: str(sum(int(u["rp"]) for u in view["own_units"] if u["life"] != "DEFEATED")),
          1 - me: "≥ %d" % int(opponent["rp_floor"])}
    sides = []
    for side in (0, 1):
        player = view["you"] if side == me else opponent
        if side == me:
            defeated = sum(1 for u in view["own_units"] if u["life"] == "DEFEATED")
        else:
            defeated = int(opponent["defeated"])
        declaration = player.get("declaration")
        if declaration:
            said = "宣言「%s」· 第 %d 轮" % (ROUTE_NAMES.get(str(declaration.get("route") or ""), "—"),
                                         int(declaration.get("declared_round") or 0))
        else:
            said = "宣言：—"
        sides.append({"side": side, "declaration": said, "relics": relics[side], "defeated": defeated, "rp": rp[side]})
    return {"sides": sides}


def _plain(payload: Dict[str, Any]) -> Dict[str, Any]:
    """payload 里只给页面用得上的朴素值（格子与单位的编号）；别的键原样字符串化，不叫 json 卡住。"""
    out = {}
    for key, value in payload.items():
        if isinstance(value, (int, str, bool)) or value is None:
            out[str(key)] = value
        elif isinstance(value, list):
            out[str(key)] = [item if isinstance(item, (int, str)) else str(item) for item in value]
        else:
            out[str(key)] = str(value)
    return out
