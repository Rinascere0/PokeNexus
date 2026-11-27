"""PCG32 确定性随机数。

与 PCG 参考实现的 ``pcg32_srandom_r(seed, seq)`` / ``pcg32_random_r`` 等价。
规则核心里**唯一**允许的随机来源；所有运算显式掩到 64/32 位。
随机整数用拒绝采样，没有模偏差；洗牌用从末尾往前的 Fisher–Yates。

RNG 只在初始化、系统抽牌、强化候选生成时被消耗；校验与预览不得调用它。
"""

from typing import Any, Dict, List, TypeVar

from .constants import MASK32, MASK64

T = TypeVar("T")

_MULT = 6364136223846793005
DEFAULT_STREAM = 54


class Rng(object):
    __slots__ = ("state", "inc")

    def __init__(self, seed: int = 0, stream: int = DEFAULT_STREAM) -> None:
        self.state = 0
        self.inc = ((stream << 1) | 1) & MASK64
        self.next_u32()
        self.state = (self.state + (seed & MASK64)) & MASK64
        self.next_u32()

    # ------------------------------------------------------------------ 基本输出
    def next_u32(self) -> int:
        old = self.state
        self.state = (old * _MULT + self.inc) & MASK64
        xorshifted = (((old >> 18) ^ old) >> 27) & MASK32
        rot = old >> 59
        return ((xorshifted >> rot) | (xorshifted << ((-rot) & 31))) & MASK32

    def bounded(self, n: int) -> int:
        """[0, n) 内的均匀整数。"""
        if n <= 0:
            raise ValueError("bounded() 需要 n > 0，收到 %r" % (n,))
        threshold = (1 << 32) % n
        while True:
            r = self.next_u32()
            if r >= threshold:
                return r % n

    # ------------------------------------------------------------------ 便捷方法
    def shuffle(self, lst: List[Any]) -> None:
        """原地洗牌（Fisher–Yates，从末尾往前）。"""
        for i in range(len(lst) - 1, 0, -1):
            j = self.bounded(i + 1)
            lst[i], lst[j] = lst[j], lst[i]

    def choice(self, lst: List[T]) -> T:
        if not lst:
            raise IndexError("choice() 于空列表")
        return lst[self.bounded(len(lst))]

    def sample(self, lst: List[T], k: int) -> List[T]:
        """无放回抽取 k 个；不修改入参。"""
        if k < 0 or k > len(lst):
            raise ValueError("无法从 %d 个元素中抽取 %d 个" % (len(lst), k))
        copy = list(lst)
        self.shuffle(copy)
        return copy[:k]

    # ------------------------------------------------------------------ 序列化
    def to_dict(self) -> Dict[str, int]:
        return {"state": self.state, "inc": self.inc}

    @classmethod
    def from_dict(cls, data: Dict[str, int]) -> "Rng":
        rng = cls.__new__(cls)
        rng.state = int(data["state"]) & MASK64
        rng.inc = int(data["inc"]) & MASK64
        return rng

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Rng) and self.state == other.state and self.inc == other.inc

    def __repr__(self) -> str:
        return "Rng(state=0x%016x, inc=0x%016x)" % (self.state, self.inc)
