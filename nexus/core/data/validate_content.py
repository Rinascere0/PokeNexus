"""数据解析与校验：宝可梦（含进化图）与卡牌。"""

from typing import Any, Dict, List, Tuple

from ..enums import CardKind, ElementType, MovementType, Role, Weather
from .defs import CardDef, EvolutionDef, SkillDef, SpeciesDef, Stats
from .ruleset import Ruleset
from .validate import as_int, check, enum_or_fail, validate_effects

_STAT_KEYS = ("hp", "atk", "arm", "mov")
_DELTA_KEYS = ("atk", "arm", "mov")


def _parse_types(raw: Any, where: str) -> Tuple[ElementType, ...]:
    check(isinstance(raw, list) and len(raw) >= 1, where + " 必须是非空数组")
    return tuple(enum_or_fail(ElementType, name, where) for name in raw)


def _parse_stats(raw: Any, where: str) -> Stats:
    check(isinstance(raw, dict), where + " 必须是对象")
    values = {key: as_int(raw.get(key), "%s.%s" % (where, key), None) for key in _STAT_KEYS}
    check(values["hp"] >= 1 and values["mov"] >= 1, where + " 的 hp 与 mov 必须 ≥ 1")
    check(values["atk"] >= 0 and values["arm"] >= 0, where + " 的 atk 与 arm 必须 ≥ 0")
    return Stats(**values)


def _evolved_stats(stats: Stats, delta: Dict[str, int], hp_delta: int) -> Stats:
    return Stats(
        hp=stats.hp + hp_delta,
        atk=stats.atk + delta.get("atk", 0),
        arm=stats.arm + delta.get("arm", 0),
        mov=stats.mov + delta.get("mov", 0),
    )


def parse_species(raw: Dict[str, Any], skills: Dict[str, SkillDef], ruleset: Ruleset
                  ) -> Tuple[Dict[str, SpeciesDef], List[str]]:
    """返回 (全部形态, 基础形态 ID 按文件顺序)。"""
    check(isinstance(raw, dict) and isinstance(raw.get("species"), list), "species.json 需要 species 数组")
    species = {}  # type: Dict[str, SpeciesDef]
    order = []  # type: List[str]
    for item in raw["species"]:
        sid = item.get("id") if isinstance(item, dict) else None
        check(isinstance(sid, str) and sid != "" and sid not in species, "species.json：ID 非法或重复 %r" % (sid,))
        w = "species[%s]" % sid
        check(isinstance(item.get("name"), str) and item["name"] != "", w + " 缺少 name")
        stage = as_int(item.get("stage"), w + ".stage")
        check(stage <= 2, w + ".stage 不能超过 2")
        skill_ids = tuple(str(s) for s in item.get("skills", []))
        check(len(skill_ids) >= 1 and len(set(skill_ids)) == len(skill_ids), w + ".skills 为空或重复")
        for skill_id in skill_ids:
            check(skill_id in skills, w + " 引用了不存在的技能 %r" % (skill_id,))
        check(any(skills[s].is_damage for s in skill_ids), w + " 必须至少有一个伤害技能")
        evolutions = []  # type: List[EvolutionDef]
        for evo in item.get("evolutions", []):
            check(isinstance(evo, dict), w + ".evolutions 含非对象项")
            ew = w + ".evolutions[%s]" % (evo.get("to"),)
            check(isinstance(evo.get("to"), str), ew + " 缺少 to")
            delta_raw = evo.get("stat_delta", {})
            check(isinstance(delta_raw, dict) and set(delta_raw) <= set(_DELTA_KEYS), ew + ".stat_delta 非法")
            delta = {key: as_int(delta_raw.get(key, 0), "%s.stat_delta.%s" % (ew, key), None)
                     for key in _DELTA_KEYS}
            check(all(value >= 0 for value in delta.values()), ew + ".stat_delta 不能为负")
            new_skill = evo.get("new_skill")
            check(new_skill in skills, ew + ".new_skill 不存在：%r" % (new_skill,))
            check(new_skill not in skill_ids, ew + ".new_skill 不得是已继承的技能")
            type_override = _parse_types(evo["type_override"], ew + ".type_override") \
                if evo.get("type_override") else None
            movement_override = enum_or_fail(MovementType, evo["movement_override"], ew + ".movement_override") \
                if evo.get("movement_override") else None
            evolutions.append(EvolutionDef(
                to=evo["to"],
                xp_cost=as_int(evo.get("xp_cost"), ew + ".xp_cost", 1),
                fragment_cost=as_int(evo.get("fragment_cost"), ew + ".fragment_cost", 1),
                stat_delta=delta, type_override=type_override,
                movement_override=movement_override, new_skill=str(new_skill),
            ))
        species[sid] = SpeciesDef(
            id=sid, name=item["name"], base=bool(item.get("base")), stage=stage,
            types=_parse_types(item.get("types"), w + ".types"),
            role=enum_or_fail(Role, item.get("role"), w + ".role"),
            movement=enum_or_fail(MovementType, item.get("movement"), w + ".movement"),
            stats=_parse_stats(item.get("stats"), w + ".stats"),
            skills=skill_ids, evolutions=tuple(evolutions),
        )
        order.append(sid)

    base_ids = [sid for sid in order if species[sid].base]
    check(len(base_ids) == ruleset.players * ruleset.team_size,
          "基础形态必须恰有 players × team_size 个，实际 %d" % len(base_ids))
    return _cross_check_species(species, ruleset), base_ids


def _cross_check_species(species: Dict[str, SpeciesDef], ruleset: Ruleset) -> Dict[str, SpeciesDef]:
    incoming = dict((sid, 0) for sid in species)  # type: Dict[str, int]
    hp_delta = int(ruleset.growth["evolve_hp_delta"])
    for sp in species.values():
        check(sp.base == (sp.stage == 0), "species[%s] 的 base 与 stage 不一致" % sp.id)
        for evo in sp.evolutions:
            target = species.get(evo.to)
            check(target is not None, "species[%s] 的进化目标不存在：%r" % (sp.id, evo.to))
            assert target is not None
            ew = "species[%s]→%s" % (sp.id, evo.to)
            incoming[evo.to] += 1
            check((not target.base) and target.stage == sp.stage + 1, ew + "：阶段必须恰好 +1")
            check(evo.xp_cost == int(ruleset.growth["stage_xp_cost"][sp.stage]), ew + "：xp_cost 与规则集不符")
            check(evo.fragment_cost == int(ruleset.growth["stage_fragment_cost"][sp.stage]),
                  ew + "：fragment_cost 与规则集不符")
            check(target.stats == _evolved_stats(sp.stats, evo.stat_delta, hp_delta),
                  "%s：目标面板应等于 基础面板 + 加成 + HP+%d" % (ew, hp_delta))
            check(target.types == (evo.type_override or sp.types), ew + "：属性不符")
            check(target.movement == (evo.movement_override or sp.movement), ew + "：移动类型不符")
            check(target.skills == sp.skills + (evo.new_skill,), ew + "：技能应为 继承 + 新增专属")
    for sid, sp in species.items():
        if not sp.base:
            check(incoming[sid] == 1, "进化形态 %s 必须恰有一个前驱，实际 %d 个" % (sid, incoming[sid]))
    return species


def parse_cards(raw: Dict[str, Any], skills: Dict[str, SkillDef], ruleset: Ruleset
                ) -> Tuple[Dict[str, CardDef], List[str]]:
    check(isinstance(raw, dict) and isinstance(raw.get("cards"), list), "cards.json 需要 cards 数组")
    cards = {}  # type: Dict[str, CardDef]
    total = 0
    for item in raw["cards"]:
        cid = item.get("id") if isinstance(item, dict) else None
        check(isinstance(cid, str) and cid != "" and cid not in cards, "cards.json：ID 非法或重复 %r" % (cid,))
        w = "card[%s]" % cid
        check(isinstance(item.get("name"), str) and item["name"] != "", w + " 缺少 name")
        check(isinstance(item.get("desc"), str) and item["desc"].strip() != "", w + " 缺少 desc（给玩家看的说明）")
        count = as_int(item.get("count"), w + ".count")
        total += count
        kind = enum_or_fail(CardKind, item.get("kind"), w + ".kind")
        effects = list(item.get("effects", []))
        if effects:
            validate_effects(effects, w)
        teach = item.get("teach")
        if kind == CardKind.TM:
            check(teach in skills, w + ".teach 不存在：%r" % (teach,))
        else:
            check(teach is None, w + " 只有学习机可以有 teach")
        weather = None
        if kind == CardKind.WEATHER:
            weather = enum_or_fail(Weather, item.get("weather"), w + ".weather")
        else:
            check(item.get("weather") is None, w + " 只有天气卡可以有 weather")
        cards[cid] = CardDef(
            id=cid, name=item["name"], count=count, ap=as_int(item.get("ap"), w + ".ap"),
            kind=kind, target_filter=str(item.get("target_filter", "")),
            effects=tuple(dict(eff) for eff in effects),  # type: ignore[arg-type]
            teach=str(teach) if teach else None, weather=weather, desc=item["desc"],
        )
    check(total == 40, "牌库总数必须为 40，实际 %d" % total)

    map_items = [str(cid) for cid in raw.get("map_items", [])]
    for cid in map_items:
        check(cid in cards, "map_items 引用了不存在的卡 %r" % (cid,))
        check(cards[cid].kind in (CardKind.CONSUMABLE, CardKind.STONE, CardKind.EVIOLITE),
              "map_items 中的 %s 必须是道具类卡牌" % cid)
    rules = ruleset.map_rules
    expected = sorted(list(rules["side_items_fixed"]) * ruleset.players + list(rules["side_items_pool"]))
    check(sorted(map_items) == expected,
          "map_items 必须等于 固定道具×双方 + 池内道具各一件；期望 %r，实际 %r" % (expected, sorted(map_items)))
    check(len(map_items) == int(rules["items_per_side"]) * ruleset.players, "map_items 数量与 items_per_side 不符")
    return cards, map_items
