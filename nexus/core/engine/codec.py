"""编解码加速：按类型注解为每个状态类生成专用的 encode / clone 函数。

通用递归版本每个节点都要走一串 isinstance，状态有约 3000 个节点，单次就要 4–5ms。
状态类的字段类型是固定的（整数、字符串、枚举、None、同类列表/字典、嵌套 dataclass），
所以可以在第一次用到某个类时生成一个专用函数：叶子字段直接取值，只有容器和嵌套对象
才递归。生成结果与通用实现逐字节一致——``tests/test_serialization.py`` 用通用实现做基准对照。
"""

import dataclasses
import typing
from enum import Enum
from typing import Any, Callable, Dict

from ..rng import Rng

Encoder = Callable[[Any], Any]
_ENCODERS = {}  # type: Dict[type, Encoder]
_CLONERS = {}  # type: Dict[type, Callable[[Any], Any]]
_LEAVES = (int, str, bool, float)
_NONE = type(None)


def _is_enum(tp: Any) -> bool:
    return isinstance(tp, type) and issubclass(tp, Enum)


def _expr_encode(name: str, tp: Any) -> str:
    """字段 → 编码表达式（以 x 为对象）。"""
    origin = getattr(tp, "__origin__", None)
    if tp is Any or tp in _LEAVES or tp is _NONE:
        return "x.%s" % name
    if _is_enum(tp):
        return "x.%s.name" % name
    if origin is list:
        arg = tp.__args__[0]
        if arg in _LEAVES or arg is Any:
            return "list(x.%s)" % name
        if _is_enum(arg):
            return "[v.name for v in x.%s]" % name
        return "_e(x.%s)" % name
    if origin is dict:
        return "_e(x.%s)" % name
    if origin is typing.Union:
        args = [a for a in tp.__args__ if a is not _NONE]
        if len(args) == 1 and _is_enum(args[0]):
            return "None if x.%s is None else x.%s.name" % (name, name)
        if len(args) == 1 and (args[0] in _LEAVES or args[0] is Any):
            return "x.%s" % name
        return "_e(x.%s)" % name          # Optional[嵌套对象] 等：递归（None 原样返回）
    return "_e(x.%s)" % name


def _expr_clone(name: str, tp: Any) -> str:
    origin = getattr(tp, "__origin__", None)
    if tp is Any or tp in _LEAVES or tp is _NONE or _is_enum(tp):
        return "x.%s" % name
    if origin is list:
        arg = tp.__args__[0]
        if arg in _LEAVES or arg is Any or _is_enum(arg):
            return "list(x.%s)" % name
        return "_c(x.%s)" % name
    if origin is dict:
        key_tp, val_tp = tp.__args__[0], tp.__args__[1]
        if (key_tp in _LEAVES or _is_enum(key_tp)) and (val_tp in _LEAVES or val_tp is Any or _is_enum(val_tp)):
            return "dict(x.%s)" % name
        return "_c(x.%s)" % name
    if origin is typing.Union:
        args = [a for a in tp.__args__ if a is not _NONE]
        if len(args) == 1 and (args[0] in _LEAVES or args[0] is Any or _is_enum(args[0])):
            return "x.%s" % name
        return "_c(x.%s)" % name          # Optional[嵌套对象]：递归（None 原样返回）
    return "_c(x.%s)" % name


def _build(cls: type) -> None:
    fields = tuple(dataclasses.fields(cls))
    hints = typing.get_type_hints(cls)
    enc_parts = ["%r: %s" % (f.name, _expr_encode(f.name, hints[f.name])) for f in fields]
    clo_parts = ["%r: %s" % (f.name, _expr_clone(f.name, hints[f.name])) for f in fields]
    namespace = {"encode": encode, "clone": clone, "cls": cls}  # type: Dict[str, Any]
    exec_code = (
        "def _enc(x, _e=encode):\n    return {%s}\n"
        "def _clo(x, _c=clone):\n"
        "    o = object.__new__(cls)\n"
        "    o.__dict__ = {%s}\n"
        "    return o\n" % (", ".join(enc_parts), ", ".join(clo_parts)))
    exec(compile(exec_code, "<codec:%s>" % cls.__name__, "exec"), namespace)
    _ENCODERS[cls] = namespace["_enc"]
    _CLONERS[cls] = namespace["_clo"]


def _ensure(cls: type) -> None:
    if dataclasses.is_dataclass(cls) and cls not in _ENCODERS:
        _build(cls)


def encode(value: Any) -> Any:
    kind = type(value)
    if kind in _LEAVES or value is None:
        return value
    enc = _ENCODERS.get(kind)
    if enc is not None:
        return enc(value)
    if kind is list:
        return [encode(item) for item in value]
    if kind is dict:
        items = sorted(value.items(), key=lambda kv: str(kv[0]))
        return dict((str(key), encode(item)) for key, item in items)
    if isinstance(value, Enum):
        return value.name
    if kind is Rng:
        return value.to_dict()
    if dataclasses.is_dataclass(kind) and not isinstance(value, type):
        _ensure(kind)
        return _ENCODERS[kind](value)
    raise TypeError("无法编码的类型：%r" % (kind,))


def clone(value: Any) -> Any:
    kind = type(value)
    if kind in _LEAVES or kind is _NONE or isinstance(value, Enum):
        return value
    clo = _CLONERS.get(kind)
    if clo is not None:
        return clo(value)
    if kind is list:
        return [clone(item) for item in value]
    if kind is dict:
        return dict((key, clone(item)) for key, item in value.items())
    if kind is Rng:
        fresh = Rng.__new__(Rng)
        fresh.state = value.state  # type: ignore[attr-defined]
        fresh.inc = value.inc  # type: ignore[attr-defined]
        return fresh
    if dataclasses.is_dataclass(kind) and not isinstance(value, type):
        _ensure(kind)
        return _CLONERS[kind](value)
    raise TypeError("无法克隆的类型：%r" % (kind,))
