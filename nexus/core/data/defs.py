"""规则定义（不可变）。

定义只描述"规则是什么"，不含任何运行状态。全部不可变，加载后不再修改。
ID 用稳定 snake_case，``name`` 只用于显示、不参与逻辑。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Optional, Tuple

from ..enums import CardKind, ElementType, MovementType, Projectile, Role, SkillShape, Weather

# ---------------------------------------------------------------------------- 效果 op

#: op 名 → 必填参数。数据校验用：缺参数即 DataError。
EFFECT_OPS = {
    "damage": ("power",),
    "fixed_damage": ("amount",),
    "heal": ("amount", "on"),
    "restore_ep": ("amount", "on"),
    "shield": ("amount", "on"),
    "status": ("kind", "on", "condition"),
    "push": ("distance", "mode"),
    "field": ("kind", "on"),
    "clear_field": ("kind", "on"),
    "scout": ("range", "max_targets", "levels"),
    "move_bonus": ("amount", "scope"),
    "delayed_damage": ("delay_rounds", "power"),
}

#: 效果作用对象
EFFECT_TARGETS = ("self", "hit", "hit_tile", "self_tile", "target_tile", "ray_end", "all")
EFFECT_CONDITIONS = ("always", "positive_hp_damage")
PUSH_MODES = ("along_ray", "away_from_caster")
SKILL_FLAGS = ("no_counter",)


# ---------------------------------------------------------------------------- 定义

@dataclass(frozen=True)
class Stats(object):
    hp: int
    atk: int
    arm: int
    mov: int


@dataclass(frozen=True)
class EvolutionDef(object):
    to: str
    xp_cost: int
    fragment_cost: int
    stat_delta: Dict[str, int]
    type_override: Optional[Tuple[ElementType, ...]]
    movement_override: Optional[MovementType]
    new_skill: str


@dataclass(frozen=True)
class SpeciesDef(object):
    id: str
    name: str
    base: bool
    stage: int
    types: Tuple[ElementType, ...]
    role: Role
    movement: MovementType
    stats: Stats
    skills: Tuple[str, ...]
    evolutions: Tuple[EvolutionDef, ...]

    def has_type(self, element: ElementType) -> bool:
        return element in self.types

    def tags(self) -> Tuple[str, ...]:
        """可用于链接匹配的标签：属性名 + 定位名（小写）。"""
        return tuple(t.name.lower() for t in self.types) + (self.role.name.lower(),)

    def match_any(self, tag_group: Iterable[str]) -> bool:
        """标签组为空表示"任意"；否则组内任一标签命中即匹配。"""
        group = tuple(tag_group)
        if not group:
            return True
        mine = set(self.tags())
        return any(tag in mine for tag in group)


@dataclass(frozen=True)
class SkillDef(object):
    id: str
    name: str
    ap: int
    ep: int
    element: Optional[ElementType]
    shape: SkillShape
    effects: Tuple[Dict[str, Any], ...]
    range: int = 0
    projectile: Projectile = Projectile.NONE
    allow_unknown: bool = False
    target_filter: str = ""      # enemy / ally / other_ally / tile / any_tile
    no_counter: bool = False

    def has_op(self, op: str) -> bool:
        return any(eff.get("op") == op for eff in self.effects)

    @property
    def is_damage(self) -> bool:
        """伤害技能：含 damage 或 delayed_damage（基础攻击不算技能）。"""
        return self.has_op("damage") or self.has_op("delayed_damage")

    @property
    def is_delayed(self) -> bool:
        return self.has_op("delayed_damage")

    @property
    def damage_power(self) -> int:
        for eff in self.effects:
            if eff.get("op") in ("damage", "delayed_damage"):
                return int(eff["power"])
        return 0

    @property
    def creates_field(self) -> bool:
        return self.has_op("field") or self.has_op("clear_field")


@dataclass(frozen=True)
class CardDef(object):
    id: str
    name: str
    count: int
    ap: int
    kind: CardKind
    target_filter: str = ""
    effects: Tuple[Dict[str, Any], ...] = field(default_factory=tuple)
    teach: Optional[str] = None      # 学习机对应的技能
    weather: Optional[Weather] = None
    desc: str = ""                   # 给玩家看的说明（仅显示，不参与逻辑）


@dataclass(frozen=True)
class AugmentDef(object):
    id: str
    name: str
    tier: str                      # normal / advanced / final
    handler: str                   # systems/augments.py 中的处理函数名
    designate: int                 # 选择时需指定的单位数
    desc: str                      # 给玩家看的说明（仅显示，不参与逻辑）
    ai_value: float                # 规则 AI 的固定估值（不影响规则）


@dataclass(frozen=True)
class FusionDef(object):
    id: str
    name: str
    handler: str
    requires: Tuple[Tuple[str, ...], Tuple[str, ...]]
    desc: str = ""                   # 给玩家看的效果说明（仅显示，不参与逻辑）

    def satisfied_by(self, tags_a: Iterable[str], tags_b: Iterable[str]) -> bool:
        """两只单位（各自的标签集合）能否组成该链接；两组要求顺序无关。"""
        ta, tb = frozenset(tags_a), frozenset(tags_b)
        ga, gb = self.requires

        def hit(tags: frozenset, group: Tuple[str, ...]) -> bool:
            return (not group) or any(tag in tags for tag in group)

        return (hit(ta, ga) and hit(tb, gb)) or (hit(ta, gb) and hit(tb, ga))


@dataclass(frozen=True)
class MapDef(object):
    id: str
    name: str
    rows: Tuple[str, ...]          # 每行一个字符串，含 9 个以空格分隔的符号


class TypeChart(object):
    """规则书 §5 简化属性表。"""

    __slots__ = ("_rows",)

    def __init__(self, raw: Dict[str, Dict[str, Iterable[str]]]) -> None:
        self._rows = {}  # type: Dict[ElementType, Dict[str, Tuple[ElementType, ...]]]
        for attack_name, row in raw.items():
            if attack_name.startswith("_"):
                continue
            self._rows[ElementType[attack_name.upper()]] = {
                key: tuple(ElementType[t.upper()] for t in row.get(key, []))
                for key in ("super", "resist", "immune")
            }

    def has(self, element: Optional[ElementType]) -> bool:
        return element is not None and element in self._rows

    def is_immune(self, attacking: Optional[ElementType], defender_types: Iterable[ElementType]) -> bool:
        """防守方的任一属性是否免疫该攻击属性。"""
        if not self.has(attacking):
            return False
        immune = self._rows[attacking]["immune"]  # type: ignore[index]
        return any(t in immune for t in defender_types)

    def modifier(self, attacking: Optional[ElementType],
                 defender_types: Iterable[ElementType]) -> int:
        """属性修正：每个被克制的目标属性 +1、每个抵抗的 −1，相加后夹在 [-2, +2]；任一免疫返回 0。"""
        if not self.has(attacking):
            return 0
        row = self._rows[attacking]  # type: Dict[str, Tuple[ElementType, ...]]
        sup, res, imm = set(row["super"]), set(row["resist"]), set(row["immune"])
        mod = 0
        for t in defender_types:
            if t in imm:
                return 0
            if t in sup:
                mod += 1
            elif t in res:
                mod -= 1
        return max(-2, min(2, mod))

    def row(self, attacking: ElementType) -> Dict[str, Tuple[ElementType, ...]]:
        return dict(self._rows[attacking])
