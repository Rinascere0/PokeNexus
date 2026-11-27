"""核心枚举。

全部为 ``IntEnum``，便于比较与排序。**序列化时写成员名而不是整数值**，
这样日后增删成员不会让旧存档错位。``tests/test_serialization.py`` 守这条约定。
"""

from enum import IntEnum, unique
from typing import Type, TypeVar

E = TypeVar("E", bound=IntEnum)


@unique
class Phase(IntEnum):
    DRAFT = 0
    DEPLOY = 1
    ROUND_START = 2      # 瞬态：由引擎在事务内自动执行并离开
    AUGMENT_CHOICE = 3
    ACTION = 4
    PENDING_CHOICE = 5
    ROUND_END = 6        # 瞬态
    FINISHED = 7


@unique
class Terrain(IntEnum):
    PLAIN = 0
    GRASS = 1
    HIGH = 2
    WATER = 3
    BRIDGE = 4
    RELIC = 5
    CORE = 6
    WALL = 7


@unique
class ContentKind(IntEnum):
    NONE = 0        # 特殊格/水域：没有隐藏内容
    EMPTY = 1       # 暗格，尚未清理的空格
    DORMANT_UNIT = 2
    ITEM = 3
    FRAGMENT = 4
    VOLTORB = 5
    DECOY = 6
    RIFT = 7


@unique
class IntelLevel(IntEnum):
    L0 = 0
    L1 = 1
    L2 = 2
    L3 = 3


@unique
class UnitLife(IntEnum):
    DORMANT = 0
    ACTIVE = 1
    DEFEATED = 2


@unique
class ActionKind(IntEnum):
    DRAFT_PICK = 0
    DEPLOY = 1
    MOVE = 2
    SCOUT = 3
    EXPLORE = 4
    MOVE_EXPLORE = 5
    AWAKEN = 6
    EMERGENCY_WAKE = 7
    BASIC_ATTACK = 8
    SKILL = 9
    DRAW = 10
    PLAY_CARD = 11
    LEARN = 12
    CHARGE = 13
    EVOLVE = 14
    UNEQUIP_EVIOLITE = 15
    SPECIALIZE = 16
    CLAIM = 17
    GUARD = 18
    DISCARD_FOR_ENERGY = 19
    LINK = 20
    DECLARE = 21
    END = 22
    CHOOSE = 23


@unique
class MovementType(IntEnum):
    LAND = 0
    WATER_WALK = 1   # 水行
    FLY = 2
    PHASE = 3        # 穿墙


@unique
class ElementType(IntEnum):
    NORMAL = 0
    FIRE = 1
    WATER = 2
    ELECTRIC = 3
    GRASS = 4
    ICE = 5
    FIGHTING = 6
    POISON = 7
    GROUND = 8
    FLYING = 9
    PSYCHIC = 10
    BUG = 11
    ROCK = 12
    GHOST = 13
    DRAGON = 14
    DARK = 15
    STEEL = 16
    FAIRY = 17


@unique
class Role(IntEnum):
    SPEED = 0
    ATTACK = 1
    DEFENSE = 2
    BALANCED = 3
    TECHNIQUE = 4
    SUPPORT = 5


@unique
class StatusKind(IntEnum):
    BURN = 0
    POISON = 1
    ELECTRIFIED = 2
    BIND = 3
    FREEZE = 4
    SLEEP = 5
    TAUNT = 6
    WEAKEN = 7
    MARK = 8
    LEECH = 9
    PROTECT = 10


@unique
class FieldKind(IntEnum):
    NONE = 0
    FIRE = 1
    WET = 2
    GRASS = 3
    SMOKE = 4
    ICE = 5


@unique
class Weather(IntEnum):
    NONE = 0
    RAIN = 1
    SUN = 2


@unique
class SkillShape(IntEnum):
    SELF = 0
    MELEE = 1
    LINE = 2
    BLAST = 3
    TARGET = 4
    AREA = 5
    GLOBAL = 6


@unique
class Projectile(IntEnum):
    NONE = 0       # 遇首个单位停
    PIERCING = 1   # 贯穿


@unique
class ContributionKind(IntEnum):
    EXPLORE = 1
    BATTLE = 2
    GROWTH = 4
    CONTROL = 8
    SUPPORT = 16


@unique
class VictoryRoute(IntEnum):
    ACE = 0          # 王牌觉醒
    RESONANCE = 1    # 团队共鸣
    HEGEMONY = 2     # 遗迹霸权
    SUPPRESSION = 3  # 战场压制
    ANNIHILATION = 4  # 全灭（无需宣言）


@unique
class PartnerKind(IntEnum):
    INITIAL = 0
    AMBUSH = 1
    REGIONAL = 2
    CENTRAL = 3


@unique
class GameResult(IntEnum):
    ONGOING = 0
    WIN_P0 = 1
    WIN_P1 = 2
    DRAW = 3


@unique
class CardKind(IntEnum):
    CONSUMABLE = 0   # 普通消耗道具（资源回收生效）
    STONE = 1        # 进化石：走 EVOLVE
    EVIOLITE = 2
    TM = 3           # 学习机：走 LEARN
    WEATHER = 4


def enum_name(value) -> str:
    """枚举 → 成员名；None 保持 None。"""
    return None if value is None else value.name  # type: ignore[return-value]


def enum_from_name(cls: Type[E], name) -> E:
    """成员名 → 枚举；None 保持 None。名字不存在时抛 KeyError。"""
    return None if name is None else cls[str(name)]  # type: ignore[return-value]
