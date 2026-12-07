"""回放（设计 07 §3）：导出、校验、按视角回放。

回放文件：``replays/<时间戳>_<seed>.json`` ::
    {schema_version, ruleset_hash, engine_version, seed, options, commands[], hashes[], result}

- ``commands`` 是全部已接受的命令（选秀、部署、对局、选择），按先后顺序
- ``hashes[i]`` 是第 i 条命令之后的状态哈希——**连同引擎随之自动执行的轮始 / 轮末事务**
- 校验：用同一个 seed 与对局选项重新开局，逐条 ``apply``，每条之后比对哈希；不一致立即报错
- 视角：玩家视角复用投影（仍然受情报规则约束）；全知视角只在对局结束后允许
"""

import dataclasses
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from nexus import SCHEMA_VERSION, __version__
from ..core.actions import GameAction
from ..core.data.registry import DataRegistry
from ..core.engine.projection import build_view
from ..core.engine.rules_engine import RulesEngine
from ..core.engine.serialization import clone
from ..core.engine.spectator import build_spectator_view
from ..core.events import ViewerEvent
from ..core.model_game import GameState
from ..core.enums import Phase
from .paths import DEFAULT
from .save_service import SaveError, default_path, read_payload, write_atomic

#: 默认的运行期目录是工程根目录下的 replays/（见 paths.py；不进版本管理）。宿主可以指定别的目录
REPLAY_DIR = DEFAULT.replays


class ReplayError(Exception):
    """回放文件不合法，或重放时与记录的哈希对不上。"""


def export(registry: DataRegistry, engine: RulesEngine, path, overwrite: bool = False) -> Path:
    """由对局历史直接导出回放。"""
    target = Path(path)
    if target.exists() and not overwrite:
        raise ReplayError("已经有一个同名回放：%s" % target.name)
    commands, hashes = [], []  # type: List[Dict[str, Any]], List[str]
    last = None  # type: Optional[str]
    for entry in engine.state.history:
        if entry.action is not None:
            if last is not None:
                hashes.append(last)               # 上一条命令连同其自动事务之后的最终哈希
            commands.append(dict(entry.action))
        last = entry.hash
    if last is not None:
        hashes.append(last)
    state = engine.state
    payload = {
        "schema_version": SCHEMA_VERSION,
        "ruleset_hash": registry.ruleset_hash,
        "engine_version": __version__,
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seed": int(state.seed),
        "options": engine.options(),
        "commands": commands,
        "hashes": hashes,
        "finished": state.phase == Phase.FINISHED,
        "result": dict((k, v) for k, v in build_spectator_view(state, registry)["result"].items())
        if state.phase == Phase.FINISHED else None,
    }
    return write_atomic(target, json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=1))


@dataclasses.dataclass
class ReplayStep(object):
    """回放中的一步：第 index 条命令之后的局面，以及这一步在双方各自眼里的样子。"""
    index: int                                   # 0 = 开局前的局面（还没有任何命令）
    action: Optional[GameAction]
    state: GameState
    events: Tuple[List[ViewerEvent], List[ViewerEvent]]   # [蓝方看到的, 红方看到的]


def replay(registry: DataRegistry, seed: int, options: Optional[Dict[str, Any]],
           commands: List[Dict[str, Any]], hashes: List[str]) -> List[ReplayStep]:
    """从零重放并逐步比对哈希。任何一条被拒绝或哈希不一致都立即抛 ReplayError。"""
    if len(hashes) != len(commands):
        raise ReplayError("回放文件里命令数（%d）与哈希数（%d）不一致" % (len(commands), len(hashes)))
    engine = RulesEngine.new_game(registry, seed, options)
    steps = [ReplayStep(0, None, clone(engine.state), ([], []))]
    for index, raw in enumerate(commands):
        try:
            action = GameAction.from_dict(raw)
        except (KeyError, TypeError, ValueError) as exc:
            raise ReplayError("第 %d 条命令无法解析：%s" % (index + 1, exc))
        result = engine.apply(action)
        if not result.accepted:
            raise ReplayError("第 %d 条命令被拒绝（%s）：%s" % (index + 1, result.error_code, raw))
        if result.state_hash != hashes[index]:
            raise ReplayError("第 %d 条命令之后的状态哈希与记录不一致：重放得到 %s…，记录是 %s…"
                              % (index + 1, result.state_hash[:12], hashes[index][:12]))
        steps.append(ReplayStep(index + 1, action, clone(engine.state),
                                (list(engine.events_for(0)), list(engine.events_for(1)))))
    return steps


class ReplayPlayer(object):
    """在一份**已经校验过**的回放上前进 / 后退，按视角取投影。"""

    def __init__(self, registry: DataRegistry, steps: List[ReplayStep], meta: Dict[str, Any]) -> None:
        self.registry = registry
        self.steps = steps
        self.meta = meta
        self.index = len(steps) - 1            # 一打开就停在最后一步；想从头看就 seek(0)
        self._views = {}  # type: Dict[Tuple[int, int], Dict[str, Any]]

    @classmethod
    def load(cls, registry: DataRegistry, path) -> "ReplayPlayer":
        try:
            payload = read_payload(path, registry.ruleset_hash)
        except SaveError as exc:
            raise ReplayError(str(exc))
        for key in ("seed", "options", "commands", "hashes"):
            if key not in payload:
                raise ReplayError("回放文件缺少 %r" % key)
        try:
            steps = replay(registry, int(payload["seed"]), payload["options"], payload["commands"],
                           [str(h) for h in payload["hashes"]])
        except SaveError as exc:
            raise ReplayError(str(exc))
        meta = dict((key, payload[key]) for key in ("seed", "options", "finished", "result", "exported_at",
                                                    "engine_version", "ruleset_hash") if key in payload)
        meta["path"] = str(path)
        return cls(registry, steps, meta)

    # ------------------------------------------------------------------ 位置
    @property
    def length(self) -> int:
        return len(self.steps)

    @property
    def finished(self) -> bool:
        return self.steps[-1].state.phase == Phase.FINISHED

    def seek(self, index: int) -> None:
        if not 0 <= index < len(self.steps):
            raise ReplayError("回放位置越界：%d（共 %d 步）" % (index, len(self.steps)))
        self.index = index

    def step_forward(self) -> bool:
        """前进一步；已经在最后一步时不动，返回 False。这一步的事件用 ``events_of`` 按玩家取。"""
        if self.index >= len(self.steps) - 1:
            return False
        self.index += 1
        return True

    def step_back(self) -> bool:
        if self.index <= 0:
            return False
        self.index -= 1
        return True

    def events_of(self, player: int, index: Optional[int] = None) -> List[ViewerEvent]:
        """第 index 步（默认当前步）在 player 眼里的事件。"""
        return list(self.steps[self.index if index is None else index].events[player])

    # ------------------------------------------------------------------ 视角
    def view_for(self, player: int, index: Optional[int] = None) -> Dict[str, Any]:
        """第 index 步时 player 自己的投影（与当时他看到的完全一样）。"""
        at = self.index if index is None else index
        key = (at, player)
        view = self._views.get(key)
        if view is None:
            view = build_view(self.steps[at].state, self.registry, player)
            self._views[key] = view
        return view

    def spectator_view(self, index: Optional[int] = None) -> Dict[str, Any]:
        """全知视图：只对已经结束的对局开放。"""
        if not self.finished:
            raise ReplayError("全知回放只在对局结束后允许：这份回放还没有结束")
        return build_spectator_view(self.steps[self.index if index is None else index].state, self.registry)


def new_replay_path(directory=REPLAY_DIR, seed: int = 0) -> Path:
    return default_path(Path(directory), seed)


def list_replays(directory=REPLAY_DIR) -> List[Dict[str, Any]]:
    """目录下的回放摘要，新的在前。坏文件也列出来（带 ``error``），不让一个坏文件挡住其余的。
    只读文件头，不重放——重放（逐步比对哈希）在真正打开时才做。"""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    out = []  # type: List[Dict[str, Any]]
    for path in sorted(folder.glob("*.json")):
        try:
            payload = read_payload(path, None)
            if not all(key in payload for key in ("seed", "commands", "hashes")):
                raise SaveError("不是回放文件：缺少必要字段")
            entry = {"path": str(path), "name": path.name, "saved_at": payload.get("exported_at", ""),
                     "seed": payload.get("seed"), "steps": len(payload["commands"]),
                     "finished": bool(payload.get("finished"))}  # type: Dict[str, Any]
        except SaveError as exc:
            entry = {"path": str(path), "name": path.name, "saved_at": "", "error": str(exc)}
        entry["mtime"] = path.stat().st_mtime
        out.append(entry)
    out.sort(key=lambda item: (-item["mtime"], item["name"]))
    return out
