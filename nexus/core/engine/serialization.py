"""序列化与状态哈希。

编解码是"按类型注解驱动"的通用实现：
- 枚举写**成员名**（不是整数），日后增删成员不会让旧存档错位
- 字典键转字符串并排序；列表保持顺序
- Rng 序列化为 {state, inc}

状态哈希 = 对"去掉 history / log 的状态"做稳定 JSON（键排序、紧凑分隔符、UTF-8）再 SHA256。
"""

import dataclasses
import hashlib
import json
import typing
from enum import Enum
from typing import Any, Dict

from ..model_game import GameState
from ..rng import Rng


class CodecError(Exception):
    """编码或解码失败。"""


from .codec import clone  # noqa: F401  转出口：引擎与测试从本模块取 clone
from .codec import encode  # 加速版：按类型注解生成的专用函数


 # ---- 通用参考实现（测试用它们对照加速版的结果）

_FIELDS_CACHE = {}  # type: Dict[type, tuple]


def _fields_of(cls: type) -> tuple:
    """dataclasses.fields() 较慢：每个类只算一次。"""
    cached = _FIELDS_CACHE.get(cls)
    if cached is None:
        cached = tuple(dataclasses.fields(cls))
        _FIELDS_CACHE[cls] = cached
    return cached


def encode_generic(value: Any) -> Any:
    # 枚举必须先于数值判断：IntEnum 也是 int 的实例
    if isinstance(value, Enum):
        return value.name
    if value is None or isinstance(value, (bool, int, str, float)):
        return value
    if isinstance(value, Rng):
        return value.to_dict()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dict((f.name, encode_generic(getattr(value, f.name))) for f in _fields_of(type(value)))
    if isinstance(value, list):
        return [encode_generic(item) for item in value]
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: str(kv[0]))
        return dict((str(key), encode_generic(item)) for key, item in items)
    raise CodecError("无法编码的类型：%r" % (type(value),))


def clone_generic(value: Any) -> Any:
    """状态的快速深拷贝（事务备份用）。

    状态只由 dataclass、list、dict、枚举、Rng 和基础类型组成，所以可以绕开通用的
    copy.deepcopy（它对每个对象都要走一遍 Python 层的派发）。语义与 deepcopy 相同。
    """
    kind = type(value)
    if kind in (int, str, float, bool) or value is None or isinstance(value, Enum):
        return value
    if kind is list:
        return [clone_generic(item) for item in value]
    if kind is dict:
        return dict((key, clone_generic(item)) for key, item in value.items())
    if kind is Rng:
        fresh = Rng.__new__(Rng)
        fresh.state = value.state  # type: ignore[attr-defined]
        fresh.inc = value.inc  # type: ignore[attr-defined]
        return fresh
    fields = _fields_of(kind)
    if dataclasses.is_dataclass(kind) and fields:
        fresh = object.__new__(kind)
        source = value.__dict__
        fresh.__dict__.update(dict((f.name, clone_generic(source[f.name])) for f in fields))
        return fresh
    raise CodecError("无法克隆的类型：%r" % (kind,))


def _decode_dataclass(cls: type, raw: Any) -> Any:
    if not isinstance(raw, dict):
        raise CodecError("%s 需要对象，收到 %r" % (cls.__name__, type(raw)))
    hints = typing.get_type_hints(cls)
    kwargs = {}
    for spec in dataclasses.fields(cls):
        if spec.name not in raw:
            raise CodecError("%s 缺少字段 %r" % (cls.__name__, spec.name))
        kwargs[spec.name] = decode(hints[spec.name], raw[spec.name])
    return cls(**kwargs)


def decode(tp: Any, raw: Any) -> Any:
    if raw is None:
        return None
    origin = getattr(tp, "__origin__", None)
    if origin is None:
        if tp is Any:
            return raw
        if isinstance(tp, type) and issubclass(tp, Enum):
            try:
                return tp[str(raw)]
            except KeyError:
                raise CodecError("%s 没有成员 %r" % (tp.__name__, raw))
        if tp is Rng:
            return Rng.from_dict(raw)
        if isinstance(tp, type) and dataclasses.is_dataclass(tp):
            return _decode_dataclass(tp, raw)
        if tp in (bool, int, float, str):
            return tp(raw)
        raise CodecError("无法解码的类型注解：%r" % (tp,))
    args = tuple(getattr(tp, "__args__", ()))
    if origin is list:
        if not isinstance(raw, list):
            raise CodecError("期望数组，收到 %r" % (type(raw),))
        return [decode(args[0], item) for item in raw]
    if origin is dict:
        if not isinstance(raw, dict):
            raise CodecError("期望对象，收到 %r" % (type(raw),))
        return dict((decode(args[0], key), decode(args[1], item)) for key, item in raw.items())
    if origin is typing.Union:
        for arg in args:
            if arg is not type(None):  # noqa: E721
                return decode(arg, raw)
        return None
    raise CodecError("无法解码的类型注解：%r" % (tp,))


def state_to_dict(state: GameState) -> Dict[str, Any]:
    return encode(state)


def state_from_dict(data: Dict[str, Any]) -> GameState:
    state = decode(GameState, data)
    if not isinstance(state, GameState):
        raise CodecError("存档内容不是 GameState")
    return state


_HASH_EXCLUDED = ("history", "log")


def state_hash(state: GameState) -> str:
    # 先排除再编码：history / log 随对局线性增长，先整体编码再丢弃会让每步越来越慢
    payload = dict((f.name, encode(getattr(state, f.name)))
                   for f in dataclasses.fields(GameState) if f.name not in _HASH_EXCLUDED)
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dumps(state: GameState, **extra: Any) -> str:
    """存档文本：版本信息 + 完整状态。"""
    payload = dict(extra)
    payload["state"] = state_to_dict(state)
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=1)
