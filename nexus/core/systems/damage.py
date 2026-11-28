"""伤害、治疗与击倒（规则书 §5；设计 04B §1.3、§1.7）。

- 技能伤害 = max(1, ATK + 威力 + 增益 − ARM − 减伤 + 属性修正)；属性免疫与守住使其为 0；随后护盾吸收
- 固定伤害无视护甲与属性，可被护盾吸收，不触发反击，也不被守住抵挡（守住只挡"直接攻击"）
- HP ≤ 0 立即击倒，不复活
- 无随机、无浮点

M3 的强化与融合通过下面的钩子接入，不需要改动本文件：
- DAMAGE_BONUS_HOOKS：(ctx, attacker, target, spec) → 额外伤害（先发制人、火翼）
- PRE_HIT_HOOKS：(ctx, attacker, target) → 受击前动作（草木皆兵、坚守阵地的护盾）
- HEAL_HOOKS：(ctx, source, target, gained) → 治疗统计（支援类 RP）
- KNOCKOUT_HOOKS：(ctx, victim, killer) → 击倒后动作（战斗惯性、宣言检查）
"""

from typing import Any, Dict, List, Optional

from ..enums import ElementType, StatusKind, UnitLife, Weather
from ..events import Ev
from ..model_units import UnitState
from . import intel, stability, status

DAMAGE_BONUS_HOOKS = []  # type: List
PRE_HIT_HOOKS = []       # type: List
HEAL_HOOKS = []          # type: List
KNOCKOUT_HOOKS = []      # type: List


class AttackSpec(object):
    """一次直接攻击的参数：技能、强袭、反击或延迟结算共用。"""

    __slots__ = ("element", "power", "name", "skill_id", "is_skill", "bonus_if_target_statused", "cause")

    def __init__(self, element: Optional[ElementType], power: int, name: str,
                 skill_id: Optional[str] = None, is_skill: bool = True,
                 bonus_if_target_statused: int = 0, cause: str = "skill") -> None:
        self.element = element
        self.power = power
        self.name = name
        self.skill_id = skill_id
        self.is_skill = is_skill
        self.bonus_if_target_statused = bonus_if_target_statused
        self.cause = cause


def weather_power_delta(weather: Weather, element: Optional[ElementType]) -> int:
    """晴：火 +1、水 −1；雨：相反。"""
    if weather == Weather.NONE or element not in (ElementType.FIRE, ElementType.WATER):
        return 0
    favoured = ElementType.FIRE if weather == Weather.SUN else ElementType.WATER
    return 1 if element == favoured else -1


def compute_damage(ctx, attacker: UnitState, target: UnitState, spec: AttackSpec) -> Dict[str, Any]:
    """返回 {damage, immune, modifier, power}。休眠目标忽略属性表但保留护甲。"""
    state = ctx.state
    registry = ctx.registry
    chart = registry.type_chart
    dormant = target.is_dormant
    immune = (not dormant) and chart.is_immune(spec.element, target.types)
    modifier = 0 if (dormant or immune) else chart.modifier(spec.element, target.types)
    power = spec.power
    if spec.is_skill:
        power += weather_power_delta(state.weather, spec.element)
    if spec.bonus_if_target_statused and target.statuses:
        power += spec.bonus_if_target_statused
    for hook in DAMAGE_BONUS_HOOKS:
        power += int(hook(ctx, attacker, target, spec))
    weakened = 1 if attacker.has_status(StatusKind.WEAKEN) else 0
    damage = 0 if immune else max(1, attacker.atk + power - target.arm - weakened + modifier)
    return {"damage": damage, "immune": immune, "modifier": modifier, "power": power}


def _already_down(target: UnitState) -> Dict[str, Any]:
    return {"damage": 0, "immune": False, "modifier": 0, "power": 0, "hp_loss": 0, "absorbed": 0,
            "guarded": False, "defeated": True}


def strike(ctx, attacker: UnitState, target: UnitState, spec: AttackSpec) -> Dict[str, Any]:
    """一次直接攻击：守住 → 护盾 → 扣血 → 睡眠唤醒 → 击倒。返回结算详情。"""
    if target.is_defeated:                             # 范围技能中途击倒的目标不再重复结算
        return _already_down(target)
    for hook in PRE_HIT_HOOKS:
        hook(ctx, attacker, target)
    result = compute_damage(ctx, attacker, target, spec)
    damage = int(result["damage"])
    guarded = False
    if target.has_status(StatusKind.PROTECT):
        status.remove(ctx, target, StatusKind.PROTECT, reason="consumed")
        guarded = True
        damage = 0
    absorbed = min(target.shield, damage)
    target.shield -= absorbed
    hp_loss = damage - absorbed
    target.hp -= hp_loss
    _note_damage(ctx.state, attacker.id, target, hp_loss)
    ctx.emit(Ev.DAMAGE, target=target.id, source=attacker.id, amount=hp_loss, absorbed=absorbed,
             damage=damage, immune=bool(result["immune"]), guarded=guarded,
             element=spec.element.name.lower() if spec.element is not None else None,
             name=spec.name, skill_id=spec.skill_id, cause=spec.cause)
    if hp_loss > 0 and target.has_status(StatusKind.SLEEP):
        status.wake(ctx, target)
    if target.hp <= 0:
        knock_out(ctx, target, attacker.id, cause=spec.name)
    result.update({"hp_loss": hp_loss, "absorbed": absorbed, "guarded": guarded, "defeated": target.is_defeated})
    return result


def fixed_damage(ctx, target: UnitState, amount: int, source_unit_id: Optional[int] = None,
                 cause: str = "") -> int:
    """固定伤害：无视护甲与属性，可被护盾吸收。返回实际 HP 损失。"""
    if target.is_defeated or amount <= 0:              # 已被击倒的单位（例如连炸两颗雷电球）不再受伤
        return 0
    absorbed = min(target.shield, amount)
    target.shield -= absorbed
    hp_loss = amount - absorbed
    target.hp -= hp_loss
    _note_damage(ctx.state, source_unit_id, target, hp_loss)
    ctx.emit(Ev.DAMAGE, target=target.id, source=source_unit_id, amount=hp_loss, absorbed=absorbed,
             damage=amount, immune=False, guarded=False, fixed=True, element=None, name=cause,
             skill_id=None, cause=cause)
    if hp_loss > 0 and target.has_status(StatusKind.SLEEP):
        status.wake(ctx, target)
    if target.hp <= 0:
        knock_out(ctx, target, source_unit_id, cause=cause)
    return hp_loss


def _note_damage(state, source_unit_id: Optional[int], target: UnitState, hp_loss: int) -> None:
    """对局统计：实际 HP 损失记到受击方，敌方来源记到攻击方。"""
    if hp_loss <= 0:
        return
    state.players[target.owner].stats.damage_taken += hp_loss
    if source_unit_id is None:
        return
    source = state.units[source_unit_id]
    if source.owner != target.owner:
        state.players[source.owner].stats.damage_dealt += hp_loss


def heal(ctx, unit: UnitState, amount: int, source_unit_id: Optional[int] = None, cause: str = "") -> int:
    """回复 HP，截断上限。返回实际回复量。"""
    if not unit.is_active or amount <= 0:
        return 0
    before = unit.hp
    unit.hp = min(unit.max_hp, unit.hp + amount)
    gained = unit.hp - before
    if gained:
        ctx.state.players[unit.owner].stats.heals += gained
        ctx.emit(Ev.HP_CHANGED, unit_id=unit.id, amount=gained, heal=True, cause=cause)
        source = ctx.state.units[source_unit_id] if source_unit_id is not None else None
        for hook in HEAL_HOOKS:
            hook(ctx, source, unit, gained)
    return gained


def knock_out(ctx, victim: UnitState, killer_unit_id: Optional[int], cause: str = "") -> None:
    """击倒：移除棋子、发奖励、触发钩子。击杀归属见 04B §1.7。"""
    from . import growth
    from ..enums import ContributionKind, ContentKind

    state = ctx.state
    victim.life = UnitLife.DEFEATED
    victim.hp = 0
    if victim.position is not None:
        tile = state.tiles[victim.position]
        if tile.occupant_id == victim.id:
            tile.occupant_id = None
        elif tile.content_kind == ContentKind.DORMANT_UNIT and tile.content_payload == victim.id:
            tile.clear_content()
    victim.position = None
    victim.statuses = []
    victim.shield = 0
    victim.vigilance = False
    victim.exposed = False
    victim.movement_bonus = 0
    killer = state.units[killer_unit_id] if killer_unit_id is not None else None
    ctx.emit(Ev.UNIT_KNOCKED_OUT, unit_id=victim.id,
             killer_unit_id=killer.id if killer is not None else None, cause=cause)
    owner = state.players[victim.owner]
    # 击倒是公开事件：对方从此知道这只单位是谁；它不再"可见"，也没有最后已知位置
    if owner.fusion is not None and victim.id in (owner.fusion.unit_a, owner.fusion.unit_b):
        owner.fusion = None                        # 链接随成员死亡失效，不可替换
    if killer is not None and killer.owner != victim.owner:
        # 击杀奖励归施加伤害的单位；施加者已死则只计玩家击杀数，不再发 XP/RP
        state.players[killer.owner].stats.kills += 1
        key = "ko:%d" % victim.id
        killer_player = state.players[killer.owner]
        if killer.is_active and not killer_player.has_xp_key(key):
            killer_player.add_xp_key(key)
            rewards = ctx.registry.ruleset.rewards
            growth.gain(state, killer, xp=int(rewards["ko_xp"]), rp=int(rewards["ko_rp"]),
                        contribution=ContributionKind.BATTLE, source="ko", events=ctx, public=True)
    else:
        state.players[1 - victim.owner].stats.kills += 1   # 环境或无归属死亡：计对方玩家击杀数
    for player in state.players:
        if player.id != victim.owner:
            intel.reveal_identity(state, player.id, victim)
        record = player.unit_intel.get(victim.id)
        if record is not None:
            record.current_visible = False
            record.last_position = None
    stability.settle(ctx)                           # 站在遗迹上的单位倒下、或相邻的敌人倒下
    for hook in KNOCKOUT_HOOKS:
        hook(ctx, victim, killer)
