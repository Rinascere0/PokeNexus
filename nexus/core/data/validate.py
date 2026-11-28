"""数据解析与校验：通用工具、规则集、效果、技能。

每个函数在数据不合法时抛 ``DataError``，消息指明出错的文件与字段。
"""

from typing import Any, Dict, Iterable, Optional

from ..enums import ActionKind, ElementType, FieldKind, Projectile, SkillShape, StatusKind
from .defs import (
    EFFECT_CONDITIONS,
    EFFECT_OPS,
    EFFECT_TARGETS,
    PUSH_MODES,
    SKILL_FLAGS,
    SkillDef,
    TypeChart,
)
from .ruleset import DataError, Ruleset

TARGET_FILTERS = ("", "enemy", "ally", "other_ally", "tile", "any_tile")
#: 作用对象由 op 自身决定、因此数据里不写 on 的效果（伤害与推动省略 on 时默认 hit，见 _DEFAULT_ON）
OP_WITHOUT_ON = ("scout", "delayed_damage")


def check(cond: bool, message: str) -> None:
    if not cond:
        raise DataError(message)


def as_int(value: Any, where: str, minimum: Optional[int] = 0) -> int:
    ok = isinstance(value, int) and not isinstance(value, bool)
    check(ok, "%s 必须是整数，收到 %r" % (where, value))
    if minimum is not None:
        check(value >= minimum, "%s 必须 ≥ %d，收到 %r" % (where, minimum, value))
    return value  # type: ignore[return-value]


def check_non_negative(raw: Any, where: str, negative_ok: Iterable[str] = ()) -> None:
    """递归检查数值非负（点路径在 negative_ok 里的除外）。"""
    if isinstance(raw, dict):
        for key, value in raw.items():
            if not str(key).startswith("_"):
                check_non_negative(value, "%s.%s" % (where, key), negative_ok)
    elif isinstance(raw, list):
        for idx, value in enumerate(raw):
            check_non_negative(value, "%s[%d]" % (where, idx), negative_ok)
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        allowed = any(where == path or where.endswith("." + path) for path in negative_ok)
        check(raw >= 0 or allowed, "%s 必须非负，收到 %r" % (where, raw))


def enum_or_fail(cls: Any, name: Any, where: str):
    check(isinstance(name, str) and name.upper() in cls.__members__, "%s 非法：%r" % (where, name))
    return cls[name.upper()]


# ---------------------------------------------------------------------------- 规则集

def validate_ruleset(raw: Dict[str, Any], ruleset: Ruleset) -> None:
    check(isinstance(raw, dict), "ruleset.json 必须是对象")
    for path in Ruleset.REQUIRED:
        ruleset.get(path)  # 缺键时 get 自己抛 DataError
    check_non_negative(raw, "ruleset", Ruleset.NEGATIVE_OK)
    order = ruleset.draft_order
    check(len(order) == ruleset.players * ruleset.team_size, "ruleset.draft_order 长度必须等于 players × team_size")
    check(all(p in range(ruleset.players) for p in order), "ruleset.draft_order 含非法玩家编号")
    for player in range(ruleset.players):
        check(order.count(player) == ruleset.team_size, "ruleset.draft_order 中每方次数必须等于 team_size")
    check(ruleset.open_draft_slots * 2 == len(order), "ruleset.open_draft_slots 必须是槽位总数的一半")
    check(len(ruleset.relic_tiles) == 3 and ruleset.central_relic_tile in ruleset.relic_tiles,
          "ruleset.relic_tiles 必须恰有 3 座且包含中央遗迹")
    check(len(ruleset.core_tiles) == ruleset.players, "ruleset.core_tiles 数量必须等于 players")
    for key in ruleset.costs:
        check(key.upper() in ActionKind.__members__, "ruleset.costs 含未知行动 %r" % (key,))
        as_int(ruleset.costs[key], "ruleset.costs.%s" % key)
    for key in ruleset.status:
        check(key.upper() in StatusKind.__members__, "ruleset.status 含未知状态 %r" % (key,))
        as_int(ruleset.status[key], "ruleset.status.%s" % key, 1)
    growth = ruleset.growth
    check(len(growth["stage_xp_cost"]) >= 2 and len(growth["stage_fragment_cost"]) >= 2,
          "ruleset.growth 至少需要两段的 XP/碎片成本")
    check("support_rp_threshold" in growth, "ruleset.growth 缺少 support_rp_threshold")
    as_int(growth["support_rp_threshold"], "ruleset.growth.support_rp_threshold", 1)
    for name in ("ace", "resonance", "hegemony", "suppression"):
        check(name in ruleset.victory, "ruleset.victory 缺少 %s" % name)
    check(ruleset.augment_tiers == ("normal", "advanced", "final"), "ruleset.augment_tiers 必须是 normal/advanced/final")


# ---------------------------------------------------------------------------- 效果

def validate_effects(effects: Any, where: str) -> None:
    check(isinstance(effects, list), "%s.effects 必须是数组" % where)
    for idx, eff in enumerate(effects):
        ew = "%s.effects[%d]" % (where, idx)
        check(isinstance(eff, dict), "%s 必须是对象" % ew)
        op = eff.get("op")
        check(op in EFFECT_OPS, "%s 含未知 op %r" % (ew, op))
        for param in EFFECT_OPS[op]:  # type: ignore[index]
            check(param in eff, "%s 缺少必填参数 %r" % (ew, param))
        if "on" in eff:
            check(eff["on"] in EFFECT_TARGETS, "%s.on 非法：%r" % (ew, eff["on"]))
        else:
            # 只有按自身规则选取目标的 op 可以不写 on；其余效果漏写 on 会在结算时被静默跳过
            check(op in OP_WITHOUT_ON or op in _DEFAULT_ON, "%s 缺少 on（效果作用对象）" % ew)
        if "condition" in eff:
            check(eff["condition"] in EFFECT_CONDITIONS, "%s.condition 非法：%r" % (ew, eff["condition"]))
        if "duration" in eff:
            check(eff["duration"] == "round_end" or (isinstance(eff["duration"], int) and eff["duration"] > 0),
                  "%s.duration 非法：%r" % (ew, eff["duration"]))
        if op == "status":
            enum_or_fail(StatusKind, eff["kind"], ew + ".kind")
        if op in ("field", "clear_field"):
            enum_or_fail(FieldKind, eff["kind"], ew + ".kind")
            check(FieldKind[str(eff["kind"]).upper()] != FieldKind.NONE, "%s.kind 不能是 NONE" % ew)
        if op == "push":
            check(eff["mode"] in PUSH_MODES, "%s.mode 非法：%r" % (ew, eff["mode"]))
            as_int(eff["distance"], ew + ".distance", 1)
        if op in ("damage", "delayed_damage"):
            as_int(eff["power"], ew + ".power", None)
        for key in ("amount", "range", "max_targets", "levels", "delay_rounds", "bonus_if_target_statused"):
            if key in eff:
                as_int(eff[key], "%s.%s" % (ew, key), None if key == "bonus_if_target_statused" else 1)
        if "scope" in eff:
            check(eff["scope"] == "next_move_this_round", "%s.scope 非法：%r" % (ew, eff["scope"]))


# ---------------------------------------------------------------------------- 技能

#: 省略 on 时的默认作用对象（规则书技能表里伤害与推动总是作用于命中的目标）
_DEFAULT_ON = {"damage": "hit", "fixed_damage": "hit", "push": "hit"}


def normalize_effect(eff: Dict[str, Any]) -> Dict[str, Any]:
    """补全效果的默认字段，返回新的 dict（不改动原始 JSON）。"""
    out = dict(eff)
    default = _DEFAULT_ON.get(str(eff.get("op")))
    if default is not None:
        out.setdefault("on", default)
    return out


def parse_skills(raw: Dict[str, Any], type_chart: TypeChart) -> Dict[str, SkillDef]:
    check(isinstance(raw, dict) and isinstance(raw.get("skills"), list), "skills.json 需要 skills 数组")
    skills = {}  # type: Dict[str, SkillDef]
    for item in raw["skills"]:
        sid = item.get("id") if isinstance(item, dict) else None
        check(isinstance(sid, str) and sid != "" and sid not in skills, "skills.json：ID 非法或重复 %r" % (sid,))
        w = "skill[%s]" % sid
        check(isinstance(item.get("name"), str) and item["name"] != "", w + " 缺少 name")
        ap = as_int(item.get("ap"), w + ".ap")
        ep = as_int(item.get("ep"), w + ".ep")
        element = None
        if item.get("element") is not None:
            element = enum_or_fail(ElementType, item["element"], w + ".element")
            check(type_chart.has(element), w + ".element 不在属性表中")
        target = item.get("target")
        check(isinstance(target, dict), w + ".target 必须是对象")
        shape = enum_or_fail(SkillShape, target.get("shape", ""), w + ".target.shape")
        rng = as_int(target.get("range", 0), w + ".target.range")
        proj_name = str(target.get("projectile", "none")).upper()
        check(proj_name in ("NONE", "PIERCING"), w + ".target.projectile 非法：%r" % (target.get("projectile"),))
        projectile = Projectile[proj_name]
        allow_unknown = bool(target.get("allow_unknown", False))
        target_filter = str(target.get("filter", ""))
        check(target_filter in TARGET_FILTERS, w + ".target.filter 非法：%r" % (target_filter,))
        if shape == SkillShape.LINE:
            check(rng >= 1, w + " 直线技能 range 必须 ≥ 1")
            check(allow_unknown, w + " 直线技能必须允许攻击未知格")
        else:
            check(projectile == Projectile.NONE, w + " 只有直线技能可以有投射方式")
            check(not allow_unknown, w + " 只有直线技能可以设置 allow_unknown")
        if shape == SkillShape.MELEE:
            check(rng == 0 and target_filter in ("enemy", "ally", "other_ally"), w + " 近战技能 filter 非法")
        if shape in (SkillShape.BLAST, SkillShape.TARGET):
            check(rng >= 1, w + " 需要 range ≥ 1")
        if shape == SkillShape.BLAST:
            check(target_filter in ("", "any_tile"), w + " 周围技能不应设置 filter")
        if shape == SkillShape.TARGET:
            check(target_filter in ("enemy", "ally", "other_ally", "tile"), w + " 单体技能 filter 非法")
        if shape == SkillShape.GLOBAL:
            check(target_filter == "enemy" and rng == 0, w + " 全图技能必须是 enemy 且无 range")
        if shape == SkillShape.SELF:
            check(target_filter == "", w + " 自身技能不应设置 filter")
        flags = item.get("flags", {})
        check(isinstance(flags, dict) and set(flags) <= set(SKILL_FLAGS), w + ".flags 非法")
        validate_effects(item.get("effects"), w)
        effects = tuple(normalize_effect(eff) for eff in item["effects"])  # type: ignore[index]
        skills[sid] = SkillDef(
            id=sid, name=item["name"], ap=ap, ep=ep, element=element, shape=shape,
            effects=effects, range=rng, projectile=projectile, allow_unknown=allow_unknown,
            target_filter=target_filter, no_counter=bool(flags.get("no_counter", False)),
        )
    check(len(skills) > 0, "skills.json 为空")
    return skills
