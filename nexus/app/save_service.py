"""存档（设计 07 §2）：原子写、加载校验。

文件：``saves/<时间戳>_<seed>.json``，内容是 ``schema_version``、``ruleset_hash``、``engine_version``、
对局选项、设置、完整状态（``state`` 里含 ``history`` 与公共日志）。

- 只在事务边界保存：控制器给出的每个状态都在事务边界上
- 原子写：同目录写临时文件 → flush → fsync → ``os.replace``
- 加载：校验 schema_version、ruleset_hash、不变量、哈希链的最后一位；不匹配就拒绝并说明原因。
  **不覆盖**已有存档，**不做**隐式迁移
"""

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from nexus import SCHEMA_VERSION, __version__
from ..core.data.registry import DataRegistry
from .paths import DEFAULT
from ..core.engine.invariants import InvariantError
from ..core.engine.invariants import check as check_invariants
from ..core.engine.rules_engine import RulesEngine
from ..core.engine.serialization import CodecError, state_hash, state_from_dict, state_to_dict


class SaveError(Exception):
    """存档写不进去或读不出来。原因见消息。"""


#: 默认的运行期目录是工程根目录下的 saves/（见 paths.py；不进版本管理）。宿主可以指定别的目录
SAVE_DIR = DEFAULT.saves


def default_path(directory: Path, seed: int, now: Optional[float] = None) -> Path:
    """``<目录>/<YYYYmmdd_HHMMSS>_<seed>.json``；同一秒内的第二份加序号，不覆盖。"""
    stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
    base = Path(directory) / ("%s_%d" % (stamp, int(seed)))
    path, serial = base.with_suffix(".json"), 1
    while path.exists():
        serial += 1
        path = Path("%s_%d.json" % (base, serial))
    return path


def write_atomic(path: Path, text: str) -> Path:
    """原子写：先写同目录下的临时文件并落盘，再替换目标。中途失败不会留下半截文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=".%s." % path.stem, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, str(path))
    except BaseException:
        if os.path.exists(temp_name):
            os.remove(temp_name)
        raise
    return path


def save(registry: DataRegistry, engine: RulesEngine, path, settings: Optional[Dict[str, Any]] = None,
         overwrite: bool = False) -> Path:
    """把对局写到 path。目标已存在且不允许覆盖时抛 SaveError。"""
    target = Path(path)
    if target.exists() and not overwrite:
        raise SaveError("已经有一个同名存档：%s" % target.name)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "ruleset_hash": registry.ruleset_hash,
        "engine_version": __version__,
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "options": engine.options(),
        "settings": dict(settings or {}),
        "state": state_to_dict(engine.state),
    }
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=1)
    return write_atomic(target, text)


class LoadedSave(object):
    def __init__(self, engine: RulesEngine, options: Dict[str, Any], settings: Dict[str, Any],
                 meta: Dict[str, Any]) -> None:
        self.engine = engine
        self.options = options
        self.settings = settings
        self.meta = meta


def read_payload(path, expected_ruleset_hash: Optional[str]) -> Dict[str, Any]:
    """读并检查文件头。存档与回放共用：schema 版本、规则集哈希、engine 版本、顶层结构。"""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise SaveError("无法读取 %s：%s" % (path, exc))
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise SaveError("%s 不是合法的 JSON：%s" % (path, exc))
    if not isinstance(payload, dict):
        raise SaveError("%s 的内容必须是一个对象" % path)
    version = payload.get("schema_version")
    if version != SCHEMA_VERSION:
        raise SaveError("存档格式版本不匹配：文件是 %r，本程序是 %d（不做隐式迁移）" % (version, SCHEMA_VERSION))
    ruleset_hash = payload.get("ruleset_hash")
    if expected_ruleset_hash is not None and ruleset_hash != expected_ruleset_hash:
        raise SaveError("规则集不一致：文件是 %s，本程序是 %s（规则数据变过，旧存档 / 回放不再适用）"
                        % (ruleset_hash, expected_ruleset_hash))
    return payload


def load(registry: DataRegistry, path) -> LoadedSave:
    """读入存档并校验。任何一项不过都抛 SaveError，不改动磁盘上的任何文件。"""
    payload = read_payload(path, registry.ruleset_hash)
    for key in ("state", "options", "settings"):
        if key not in payload:
            raise SaveError("存档缺少 %r" % key)
    try:
        state = state_from_dict(payload["state"])
    except (CodecError, KeyError, TypeError, ValueError) as exc:
        raise SaveError("存档内容无法解析：%s" % exc)
    if state.ruleset_hash != registry.ruleset_hash:
        raise SaveError("存档里的规则集标记与本程序不一致")
    try:
        check_invariants(state, registry)
    except InvariantError as exc:
        raise SaveError("存档状态不合法：%s" % exc)
    if state.history and state.history[-1].hash != state_hash(state):
        raise SaveError("存档的哈希链对不上：文件被改动过，或不是在事务边界上保存的")
    engine = RulesEngine(registry, state)
    meta = dict((key, payload[key]) for key in ("engine_version", "saved_at") if key in payload)
    return LoadedSave(engine, payload["options"], payload["settings"], meta)


def summary(path) -> Dict[str, Any]:
    """列表用的摘要：时间、seed、轮次、阶段、是不是 AI 在执子。只读文件头与少量字段。"""
    payload = read_payload(path, None)
    state = payload.get("state") or {}
    players = state.get("players") or []
    return {
        "path": str(path), "name": Path(path).name,
        "saved_at": payload.get("saved_at", ""),
        "schema_version": payload.get("schema_version"),
        "seed": state.get("seed"), "round": state.get("round"), "phase": state.get("phase"),
        "settings": payload.get("settings") or {},
        "ap": [p.get("ap") for p in players],
    }


def list_saves(directory=SAVE_DIR) -> List[Dict[str, Any]]:
    """目录下的存档摘要，新的在前。坏文件也列出来（带 ``error``），不让一个坏文件挡住其余的。"""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    out = []  # type: List[Dict[str, Any]]
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith("settings"):
            continue
        try:
            entry = summary(path)
        except SaveError as exc:
            entry = {"path": str(path), "name": path.name, "saved_at": "", "error": str(exc)}
        else:
            if entry["schema_version"] != SCHEMA_VERSION:
                entry["error"] = "格式版本 %r 与本程序不一致" % (entry["schema_version"],)
        entry["mtime"] = path.stat().st_mtime
        out.append(entry)
    out.sort(key=lambda item: (-item["mtime"], item["name"]))
    return out
