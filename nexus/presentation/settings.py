"""界面设置：动画与速度、快速交接、新对局的自动拦截默认值、棋盘坐标、日志字号、开发菜单。

存在运行期目录的 ``saves/settings.json``（默认在工程根目录下，见 ``app/paths.py``；不进版本管理）。文件缺失、
损坏或有陌生的键都按默认值处理——设置出问题不该让程序起不来。写盘走 ``save_service.write_atomic``。
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional

from ..app.paths import DEFAULT
from ..app.save_service import write_atomic

#: 默认的设置文件。用到时才取：宿主可以指定别的（``Settings.load(path)``），测试会把它指到临时目录
SETTINGS_FILE = DEFAULT.settings

#: 键 → (默认值, 校验函数)
DEFAULTS = {
    "animations": (True, bool),
    "animation_speed": (1.0, float),            # 倍速，0.5–3
    "fast_handoff": (False, bool),
    "intercept_default": ([True, True], list),  # 新对局对话框里"自动拦截"的初始勾选 [蓝, 红]
    "show_coordinates": (True, bool),
    "log_font_size": (10, int),
    "developer_menu": (False, bool),
    "ai_delay_ms": (400, int),                  # 人机对局里 AI 每步之间的停顿
}


class Settings(object):
    __slots__ = tuple(DEFAULTS) + ("path",)

    def __init__(self, data: Dict[str, Any] = None, path: Optional[Path] = None) -> None:
        self._apply({})
        self._apply(data or {})
        self.path = Path(path) if path is not None else None     # save() 写回这里；None 是默认的那一个

    def _apply(self, data: Dict[str, Any]) -> None:
        for key, (default, kind) in DEFAULTS.items():
            value = data.get(key, default)
            try:
                value = self._coerce(value, kind, default)
            except (TypeError, ValueError):
                value = default
            object.__setattr__(self, key, value)

    @staticmethod
    def _coerce(value: Any, kind: type, default: Any) -> Any:
        if kind is bool:
            return bool(value) if isinstance(value, (bool, int)) else default
        if kind is float:
            return min(3.0, max(0.5, float(value)))
        if kind is int:
            return int(value)
        pair = [bool(v) for v in value][:2] if isinstance(value, (list, tuple)) else []
        return pair if len(pair) == 2 else default

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "Settings":
        target = Path(path) if path is not None else SETTINGS_FILE      # 用到时才取：测试可以把它指到临时目录
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls(path=target)                     # 读不到也记着这个文件：之后 save() 写回这里，不是默认的那一个
        return cls(data if isinstance(data, dict) else {}, target)

    def to_dict(self) -> Dict[str, Any]:
        return dict((key, getattr(self, key)) for key in DEFAULTS)

    def save(self, path: Optional[Path] = None) -> Path:
        """写到 ``path``；没给就是读进来的那一个（``load``），再没有就是默认的 ``SETTINGS_FILE``。"""
        target = Path(path) if path is not None else (self.path if self.path is not None else SETTINGS_FILE)
        return write_atomic(target, json.dumps(self.to_dict(), ensure_ascii=False, indent=1, sort_keys=True))
