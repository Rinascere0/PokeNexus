"""界面模型（不依赖 Qt）：把 PlayerView（玩家视角）或全知视图（结算屏 / 全知回放）整理成
界面直接可画的 ``BoardModel``，再把投影里的字段写成给玩家看的文字。

界面自己不做任何规则计算：合法目标、费用、预览全部来自投影与引擎给出的合法命令；
这里只做"搬运与排版"，不做判断。
"""

from typing import Any, Dict, List, Optional, Tuple

from ..core.actions import CommandOption, GameAction
from ..core.constants import tile_name
from ..core.engine.forecast import (BASIC_ATTACK, covered_tiles, damage_estimate, enemy_at, enemy_record,
                                   estimate_text)
from ..core.engine.render_util import TYPE_TEXT
from ..core.enums import ActionKind as Kind

SIDE_NAMES = {0: "蓝方", 1: "红方"}
ROUTE_NAMES = {"ace": "王牌觉醒", "resonance": "团队共鸣", "hegemony": "遗迹霸权", "suppression": "战场压制",
               "annihilation": "全灭"}
ACTION_NAMES = {
    Kind.DRAFT_PICK: "选择", Kind.DEPLOY: "部署", Kind.MOVE: "移动", Kind.SCOUT: "侦察", Kind.EXPLORE: "探索",
    Kind.MOVE_EXPLORE: "移动探索", Kind.AWAKEN: "唤醒", Kind.EMERGENCY_WAKE: "紧急唤醒",
    Kind.BASIC_ATTACK: "强袭", Kind.SKILL: "技能", Kind.DRAW: "抽卡", Kind.PLAY_CARD: "使用卡牌",
    Kind.LEARN: "学习技能", Kind.CHARGE: "蓄力", Kind.EVOLVE: "进化", Kind.UNEQUIP_EVIOLITE: "解除辉石",
    Kind.SPECIALIZE: "专精", Kind.CLAIM: "遗迹共鸣", Kind.GUARD: "警戒", Kind.DISCARD_FOR_ENERGY: "弃牌转换",
    Kind.LINK: "建立链接", Kind.DECLARE: "胜利宣言", Kind.END: "结束轮次", Kind.CHOOSE: "选择",
}
CLUE_GLYPH = {"life": "生", "energy": "能", "electric": "电", "item": "物", "none": "无"}
KIND_GLYPH = {"item": "物", "fragment": "片", "rift": "隙", "danger": "危", "voltorb": "危", "decoy": "危",
              "empty": "空"}
KIND_TEXT = {"item": "道具", "fragment": "成长资源", "rift": "裂隙", "danger": "危险", "voltorb": "雷电球",
             "decoy": "拟态", "empty": "空格"}
CLUE_TEXT = {"life": "生命反应", "energy": "能量反应", "electric": "电磁反应", "item": "物资", "none": "无反应"}
SPECIALIZE_NAMES = {"atk": "攻击 +1", "arm": "护甲 +1", "ep": "EP 上限 +1"}
REPLACE_PREFIX = "replace:"
#: 地形、场地、异常的中文名（投影里给的是英文键；显示给人看的一律经过这几张表）
TERRAIN_NAMES = {"plain": "平地", "grass": "草丛", "high": "高台", "water": "水域", "bridge": "桥梁", "relic": "遗迹",
                 "core": "核心", "wall": "岩壁"}
FIELD_NAMES = {"fire": "火焰", "wet": "潮湿", "grass": "草场", "smoke": "烟雾", "ice": "冰面"}
STATUS_NAMES = {"burn": "灼烧", "poison": "中毒", "electrified": "感电", "bind": "束缚", "freeze": "冰冻",
                "sleep": "睡眠", "taunt": "挑衅", "weaken": "虚弱", "mark": "标记", "leech": "寄生",
                "protect": "守住"}
#: 卡牌的种类（投影里给的是英文键）
CARD_KIND_NAMES = {"consumable": "道具", "weather": "天气卡", "tm": "学习机", "stone": "进化石", "eviolite": "进化辉石"}
#: 对局里单位的三种状态（投影里给的是英文键）
LIFE_NAMES = {"ACTIVE": "激活", "DORMANT": "休眠", "DEFEATED": "已击倒"}
#: 单位的移动方式名（投影给的是英文键；选秀卡、部署名单与网页版共用）
MOVEMENT_NAMES = {"land": "陆地", "water_walk": "水行", "fly": "飞行", "phase": "穿墙"}
#: 技能的形状名
SHAPE_NAMES = {"self": "自身", "melee": "近战", "line": "直线", "blast": "周围", "target": "指定", "area": "区域",
               "global": "全图"}


def skill_line(skill: Dict[str, Any]) -> str:
    """技能的一行说明：费用、形状、主要效果（单位面板与网页版的技能条共用）。"""
    parts = ["%d AP / %d EP" % (int(skill["ap"]), int(skill["ep"]))]
    if skill["shape"] != "self":
        parts.append(SHAPE_NAMES.get(str(skill["shape"]), str(skill["shape"]))
                     + (str(skill["range"]) if skill["range"] else ""))
    for effect in skill["effects"]:
        op = str(effect["op"])
        if op == "damage":
            parts.append("威力 %+d" % int(effect["power"]))
        elif op == "heal":
            parts.append("回复 %d" % int(effect["amount"]))
        elif op == "shield":
            parts.append("护盾 %d" % int(effect["amount"]))
        elif op == "status" and effect.get("on") != "self":
            parts.append(STATUS_NAMES.get(str(effect["kind"]), "异常"))
        elif op == "scout":
            parts.append("侦察 %d 格" % int(effect["max_targets"]))
        elif op == "move_bonus":
            parts.append("移动 +%d" % int(effect["amount"]))
        elif op == "restore_ep":
            parts.append("EP +%d" % int(effect["amount"]))
    if skill.get("no_counter"):
        parts.append("不触发反击")
    return " · ".join(parts)


class TileModel(object):
    __slots__ = ("id", "terrain", "field", "dark", "glyph", "text", "owner", "unit")

    def __init__(self, tile_id: int, terrain: str, field: Optional[Dict[str, Any]]) -> None:
        self.id = tile_id
        self.terrain = terrain
        self.field = field
        self.dark = False
        self.glyph = ""          # 暗格上的标记：? / 线索字 / 类别字
        self.text = ""           # 悬停时的情报文字
        self.owner = None        # 遗迹 / 核心的控制方
        self.unit = None         # type: Optional[UnitModel]

    @property
    def name(self) -> str:
        return tile_name(self.id)


class UnitModel(object):
    __slots__ = ("key", "unit_id", "owner", "species_id", "name", "hp", "max_hp", "shield", "ep", "max_ep",
                 "statuses", "dormant", "known", "token", "position", "role", "types")

    def __init__(self, key: str, owner: Optional[int], position: Optional[int]) -> None:
        self.key = key           # 界面内部用的稳定键："own:3" / "enemy:T1" / "spec:5"
        self.unit_id = None      # type: Optional[int]   # 真实单位 ID（敌方身份未揭示时为 None）
        self.owner = owner
        self.species_id = ""
        self.name = ""
        self.hp = 0
        self.max_hp = 0
        self.shield = 0
        self.ep = 0
        self.max_ep = 0
        self.statuses = []       # type: List[str]
        self.dormant = False
        self.known = True        # False = 身份未知的可见敌人：画剪影 + 令牌
        self.token = None        # type: Optional[str]
        self.position = position
        self.role = ""
        self.types = []          # type: List[str]

    @property
    def active(self) -> bool:
        return not self.dormant


class BoardModel(object):
    __slots__ = ("tiles", "units", "ghosts")

    def __init__(self) -> None:
        self.tiles = []  # type: List[TileModel]
        self.units = []  # type: List[UnitModel]
        self.ghosts = []  # type: List[Tuple[str, int, str]]   # (令牌, 最后已知位置, 名称)

    def unit_at(self, tile: int) -> Optional[UnitModel]:
        for unit in self.units:
            if unit.position == tile:
                return unit
        return None

    def unit_by_key(self, key: str) -> Optional[UnitModel]:
        for unit in self.units:
            if unit.key == key:
                return unit
        return None


def _dark(tile: TileModel, intel: Optional[Dict[str, Any]]) -> None:
    """暗格：按玩家自己的情报等级决定显示什么。"""
    tile.dark = True
    if not intel:
        tile.glyph, tile.text = "?", "未知：只知道地形"
        return
    level = intel.get("level")
    if level == "L1":
        clue = str(intel.get("clue"))
        tile.glyph, tile.text = CLUE_GLYPH.get(clue, "?"), "线索：" + CLUE_TEXT.get(clue, "不明")
    elif level in ("L2", "L3"):
        kind = intel.get("kind")
        if kind == "danger" or kind in ("voltorb", "decoy"):
            tile.glyph = "危"
            tile.text = "危险：" + KIND_TEXT.get(str(intel.get("trap")), "类别未知")   # L3：雷电球 / 拟态
        elif kind == "item":
            tile.glyph = "物"
            tile.text = "道具：" + card_name(str(intel.get("item")))                 # L3：哪一张牌
        else:
            tile.glyph = KIND_GLYPH.get(str(kind), "?")
            tile.text = KIND_TEXT.get(str(kind), "已识别")
    else:
        tile.glyph, tile.text = "?", "未知"


def card_name(card_id: str) -> str:
    """卡牌在公开的卡牌表里的名字；只是个类别（或者表里没有）时说"类别未知"。"""
    cards = get_registry().cards
    return cards[card_id].name if card_id in cards else "类别未知"


def card_text(card: Dict[str, Any]) -> str:
    """一张手牌的说明（悬停提示）：种类，加上它的效果——文字是卡牌数据里的 ``desc``，取自规则书。"""
    kind = CARD_KIND_NAMES.get(str(card.get("kind")), str(card.get("kind")))
    return "种类：%s\n%s" % (kind, card.get("desc") or "")


def _own_unit(data: Dict[str, Any], tile: int, me: int) -> UnitModel:
    unit = UnitModel("own:%d" % int(data["id"]), me, tile)
    unit.unit_id = int(data["id"])
    unit.species_id = data["species_id"]
    unit.name = data["name"]
    unit.hp, unit.max_hp = int(data["hp"]), int(data["max_hp"])
    unit.shield = int(data["shield"])
    unit.ep, unit.max_ep = int(data["ep"]), int(data["max_ep"])
    unit.statuses = [str(s["kind"]) for s in data["statuses"]]
    unit.dormant = data["life"] == "DORMANT"
    unit.role, unit.types = data["role"], list(data["types"])
    return unit


def _enemy_unit(record: Dict[str, Any], tile: int, me: int) -> UnitModel:
    unit = UnitModel("enemy:%s" % record["token"], 1 - me, tile)
    unit.token = record["token"]
    unit.known = bool(record["species_known"])
    unit.unit_id = record["unit_id"] if unit.known else None
    unit.species_id = record["species_id"] or ""
    unit.name = record["name"] if unit.known else "未知"
    stats = record.get("stats")
    if stats:
        unit.hp, unit.max_hp = int(stats["hp"]), int(stats["max_hp"])
    unit.statuses = [str(s["kind"]) for s in (record.get("statuses") or [])]
    unit.role, unit.types = record.get("role") or "", list(record["types"])
    return unit


def build_board(view: Dict[str, Any]) -> BoardModel:
    """玩家视角：只画这份投影里有的东西。"""
    me = int(view["meta"]["viewer"])
    own = dict((int(u["id"]), u) for u in view["own_units"])
    enemies = dict((e["token"], e) for e in view["enemy_units"])
    model = BoardModel()
    for info in view["tiles"]:
        tile = TileModel(info["id"], info["terrain"], info["field"])
        tile.owner = info["claim_owner"]
        occupant = info["occupant"]
        if isinstance(occupant, int):
            tile.unit = _own_unit(own[occupant], info["id"], me)
        elif isinstance(occupant, str) and occupant in enemies:
            tile.unit = _enemy_unit(enemies[occupant], info["id"], me)
        elif info["own_unit"] is not None and int(info["own_unit"]) in own:
            tile.unit = _own_unit(own[int(info["own_unit"])], info["id"], me)     # 已定位的休眠伙伴
        else:
            token = (info.get("intel") or {}).get("unit_token")
            if token in enemies:                                              # 已识别的敌方休眠单位
                tile.unit = _enemy_unit(enemies[token], info["id"], me)
                tile.unit.dormant = True
        if tile.unit is None:
            if info["cleared"]:
                tile.text = ""
            else:
                _dark(tile, info.get("intel"))
        model.tiles.append(tile)
    model.units = [t.unit for t in model.tiles if t.unit is not None]
    for record in view["enemy_units"]:
        # 现在看不见的敌人：如果他最后出现过的位置我们知道，就在那里画一个虚影。
        # （投影里看不见的敌人 ``position`` 一律是 None，位置要看 ``last_position``。）
        last = record["last_position"]
        if record["defeated"] or record["visible"] or last is None or model.unit_at(last) is not None:
            continue
        model.ghosts.append((record["token"], int(last), record["name"] if record["species_known"] else "未知"))
    return model


def build_spectator_board(spec: Dict[str, Any], registry) -> BoardModel:
    """全知视角（结算屏 / 已结束对局的回放）：所有真值都画出来。"""
    units = dict((int(u["id"]), u) for u in spec["units"])
    model = BoardModel()
    for info in spec["tiles"]:
        tile = TileModel(info["id"], info["terrain"], info["field"])
        tile.owner = info["claim_owner"]
        content = info.get("content")
        occupant = info["occupant"]
        if occupant is not None:
            tile.unit = _spec_unit(units[occupant], info["id"])
        elif content and content.get("unit") is not None:
            tile.unit = _spec_unit(units[content["unit"]], info["id"])          # 休眠单位就在这一格
        if tile.unit is None and content:
            kind = str(content["kind"])
            tile.dark = True
            tile.glyph = KIND_GLYPH.get(kind, "?")
            if kind == "item":
                card_id = str(content.get("item"))
                tile.text = "道具：" + (registry.cards[card_id].name if card_id in registry.cards else card_id)
            else:
                tile.text = KIND_TEXT.get(kind, kind)
        model.tiles.append(tile)
    model.units = [t.unit for t in model.tiles if t.unit is not None]
    return model


def _spec_unit(data: Dict[str, Any], tile: int) -> UnitModel:
    unit = UnitModel("spec:%d" % int(data["id"]), int(data["owner"]), tile)
    unit.unit_id = int(data["id"])
    unit.species_id = data["species_id"]
    unit.name = data["name"]
    unit.hp, unit.max_hp = int(data["hp"]), int(data["max_hp"])
    unit.shield = int(data["shield"])
    unit.ep, unit.max_ep = int(data["ep"]), int(data["max_ep"])
    unit.statuses = [str(s["kind"]) for s in data["statuses"]]
    unit.dormant = data["life"] == "DORMANT"
    unit.role, unit.types = data["role"], list(data["types"])
    return unit


# ------------------------------------------------------------------ 文字辅助

def side_name(player: Optional[int]) -> str:
    return SIDE_NAMES.get(player, "—")


def options_by_unit(options: List[CommandOption]) -> Dict[Optional[int], List[CommandOption]]:
    """合法命令按行动单位归并；不归属单位的（抽卡、宣言……）归到 None。"""
    grouped = {}  # type: Dict[Optional[int], List[CommandOption]]
    for option in options:
        grouped.setdefault(option.action.unit_id, []).append(option)
    return grouped


def cost_text(option: CommandOption) -> str:
    parts = ["免费"] if option.cost.is_free else ["%d AP" % option.ap]
    if option.cost.fatigue_ap:
        parts.append("疲劳 +%d" % option.cost.fatigue_ap)
    if option.cost.ep:
        parts.append("%d EP" % option.cost.ep)
    return " + ".join(parts)


def _card_name(view: Dict[str, Any], instance: Optional[int]) -> str:
    for card in view["you"]["hand"]:
        if card["instance"] == instance:
            return card["name"]
    return ""


def unit_of(view: Dict[str, Any], unit_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """己方单位在投影里的条目。"""
    for unit in view["own_units"]:
        if unit["id"] == unit_id:
            return unit
    return None


def _unit_name(view: Dict[str, Any], unit_id: Optional[int]) -> str:
    unit = unit_of(view, unit_id)
    return unit["name"] if unit is not None else ""


def option_title(option: CommandOption, view: Dict[str, Any]) -> str:
    """按钮上的名字：行动名，必要时带上技能 / 卡牌 / 路线。"""
    action = option.action
    name = ACTION_NAMES[action.kind]
    if action.kind == Kind.SKILL:
        return _skill_name(view, action.unit_id, action.skill_id)
    if action.kind == Kind.PLAY_CARD or action.kind in (Kind.LEARN, Kind.DISCARD_FOR_ENERGY):
        return _card_name(view, action.card_instance_id)
    if action.kind == Kind.DECLARE:
        return "宣言：" + ROUTE_NAMES.get(action.route or "", action.route or "")
    if action.kind == Kind.SPECIALIZE:
        return "专精：" + SPECIALIZE_NAMES.get(action.route or "", "")
    return name


def _skill_name(view: Dict[str, Any], unit_id: Optional[int], skill_id: Optional[str]) -> str:
    for unit in view["own_units"]:
        if unit["id"] == unit_id:
            for skill in unit["skills"]:
                if skill["id"] == skill_id:
                    return skill["name"]
    return skill_id or ""


def skill_of(view: Dict[str, Any], unit_id: Optional[int], skill_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """己方单位的某个技能在投影里的条目（射程、形状、效果都从这里来）。"""
    unit = unit_of(view, unit_id)
    if unit is None:
        return None
    for skill in unit["skills"]:
        if skill["id"] == skill_id:
            return skill
    return None


def option_detail(option: CommandOption, view: Dict[str, Any]) -> str:
    """选择对话框里的一行说明。"""
    action = option.action
    unit_id = action.unit_id
    if action.kind == Kind.EVOLVE:
        species = next((u for u in view["own_units"] if u["id"] == unit_id), None)
        target = next((e for e in (species["evolves"] if species else []) if e["to"] == action.route), None)
        if target is None:
            return action.route or ""
        paid = _card_name(view, action.card_instance_id) if action.card_instance_id is not None else "%d 碎片" % target["fragment_cost"]
        rules = get_registry()
        skill = rules.skills[target["new_skill"]].name if target["new_skill"] in rules.skills else target["new_skill"]
        return "进化为 %s（新技能 %s；支付 %s）" % (target["name"], skill, paid)
    if action.kind == Kind.LEARN:
        return _learn_text(view, action) + _replaced_text(view, unit_id, action)
    if action.kind == Kind.LINK:
        rules = get_registry()                                       # route 是链接的 ID：给人看的是它的名字
        link = rules.fusions[action.route] if action.route in rules.fusions else None
        effect = "——%s" % link.desc if link is not None and link.desc else ""
        return "链接「%s」：%s ↔ %s%s" % (link.name if link else (action.route or ""), _unit_name(view, unit_id),
                                       _unit_name(view, action.target_unit), effect)
    if action.kind == Kind.PLAY_CARD:
        return "%s → %s" % (_card_name(view, action.card_instance_id), _unit_name(view, unit_id))
    if action.kind == Kind.DISCARD_FOR_ENERGY:
        return "弃置 %s：%s +1 EP" % (_card_name(view, action.card_instance_id), _unit_name(view, unit_id))
    if action.kind == Kind.DECLARE:
        return "宣言「%s」%s" % (ROUTE_NAMES.get(action.route or "", ""), "（王牌：%s）" % _unit_name(view, unit_id) if unit_id is not None else "")
    if action.kind == Kind.SKILL and action.target_unit is not None:
        record = enemy_record(view, action.target_unit)           # 全图技能：对哪个已揭示的目标
        return "%s → %s%s" % (_skill_name(view, unit_id, action.skill_id),
                              record["name"] if record else str(action.target_unit),
                              "" if record and record["species_known"] else "（%s）" % action.target_unit)
    return option_title(option, view)


def _learn_text(view: Dict[str, Any], action: GameAction) -> str:
    """学习机教的是哪个技能：卡牌定义里的 teach 指向公开的技能表。"""
    card = next((c for c in view["you"]["hand"] if c["instance"] == action.card_instance_id), None)
    if card is None:
        return "学习技能"
    rules = get_registry()
    return "学习 %s（%s）" % (rules.skills[rules.cards[card["id"]].teach].name, card["name"])


def _replaced_text(view: Dict[str, Any], unit_id: Optional[int], action: GameAction) -> str:
    for item in action.choice_ids:
        if item.startswith(REPLACE_PREFIX):
            return "（替换 %s）" % _skill_name(view, unit_id, item[len(REPLACE_PREFIX):])
    return ""


def attack_summary(view: Dict[str, Any], action: GameAction) -> str:
    """攻击类命令的已知信息预览：对已揭示的目标给伤害估计，对未知格给风险提示。"""
    unit = next((u for u in view["own_units"] if u["id"] == action.unit_id), None)
    if unit is None:
        return ""
    if action.kind == Kind.BASIC_ATTACK:                      # 强袭不是技能：只打相邻的一格
        if action.target_tile is None:
            return ""
        skill, covered = BASIC_ATTACK, [int(action.target_tile)]
    else:
        skill = skill_of(view, action.unit_id, action.skill_id)
        if skill is None:
            return ""
        if skill["shape"] == "global":
            return "全图锁定已揭示的目标；下一轮开始时结算"
        covered = covered_tiles(view, unit, skill, action.target_tile)
    lines = []
    for tile in covered:
        record, dormant = enemy_at(view, tile)
        if record is not None:
            estimate = damage_estimate(view, get_registry(), unit, skill, record, dormant)
            lines.append("%s：%s" % (tile_name(tile), estimate_text(estimate)))
            if dormant:
                lines.append("  目标处于休眠：受击后若存活会自动激活")
        elif view["tiles"][tile]["cleared"]:
            continue
        else:
            lines.append("%s：未知内容——可能击中休眠的敌人、触发雷电球（自己受伤 3 点），也可能只是拆掉道具或清空"
                         % tile_name(tile))
    return "\n".join(lines)


_REGISTRY = None  # type: Any


def get_registry():
    """规则定义（图鉴、技能、卡牌）。伤害估计要查公开的属性表，选择对话框要查技能与卡牌的名字。"""
    global _REGISTRY
    if _REGISTRY is None:
        from ..core.data.registry import DataRegistry   # 用到才加载：无界面的测试不必读素材与数据
        _REGISTRY = DataRegistry.load()
    return _REGISTRY


def tile_intel_text(view: Dict[str, Any], tile: int) -> str:
    """悬停一格时显示的情报：地形、控制、场地、自己的情报等级。"""
    info = view["tiles"][tile]
    parts = ["%s · %s" % (tile_name(tile), TERRAIN_NAMES.get(info["terrain"], info["terrain"]))]
    if info["claim_owner"] is not None:
        parts.append("控制：" + side_name(info["claim_owner"]))
    if info["field"]:
        parts.append("场地：" + FIELD_NAMES.get(str(info["field"]["kind"]), str(info["field"]["kind"])))
    if info["cleared"]:
        parts.append("已清理")
    else:
        model = TileModel(tile, info["terrain"], info["field"])
        _dark(model, info.get("intel"))
        parts.append(model.text)
    return "  ".join(parts)


def event_lines(events) -> List[str]:
    return [ev.text for ev in events]


ROLE_NAMES = {"speed": "速度", "attack": "攻击", "defense": "防御", "balanced": "均衡", "technique": "技巧",
              "support": "支援"}
TYPE_NAMES = TYPE_TEXT        # 属性的中文名与引擎日志共用一张表


def type_text(types: List[str]) -> str:
    """属性列表写成"一般／飞行"；表里没有的属性原样写出。"""
    return "／".join(TYPE_NAMES.get(name, name) for name in types)


def public_powers(player: Dict[str, Any]) -> str:
    """顶栏里跟在 AP、CP 后面的两样公开信息：强化有几个、有没有建立链接（强化的种类只有本人知道）。
    ``player`` 可以是投影里的 ``you``（带着自己的强化列表）、``opponent``（只有个数），或全知视图里的一方。"""
    augments = player.get("augments")
    count = len(augments) if isinstance(augments, list) else int(player.get("augment_count", 0))
    linked = player.get("fusion") is not None or bool(player.get("link_established"))
    return " · 强化 %d%s" % (count, " · 已链接" if linked else "")


def own_powers_lines(view: Dict[str, Any]) -> List[str]:
    """这位玩家自己的强化与融合链接——选过之后随时能回看它们是做什么的（说明来自规则数据里的 desc）。
    这是他的私有信息：换观看者之前要清掉。没有就返回空列表。"""
    rules = get_registry()
    you, lines = view["you"], []  # type: Dict[str, Any], List[str]
    targets = you.get("augment_targets") or {}
    for augment_id in you["augments"]:
        augment = rules.augments.get(augment_id)
        if augment is None:
            continue
        line = "· %s：%s" % (augment.name, augment.desc)
        named = [name for name in (_unit_name(view, unit_id) for unit_id in targets.get(augment_id, [])) if name]
        if named:
            line += "（指定给 %s）" % "、".join(named)
        lines.append(line)
    fusion = you.get("fusion")
    if fusion is not None and fusion["link_id"] in rules.fusions:
        link = rules.fusions[fusion["link_id"]]
        lines.append("链接「%s」：%s ↔ %s —— %s" % (
            link.name, _unit_name(view, fusion["unit_a"]), _unit_name(view, fusion["unit_b"]), link.desc))
    return lines


def unit_texts(view: Dict[str, Any]) -> Dict[int, str]:
    """己方各单位在选择框里的一行说明（指定单位的强化、弃牌转换、用卡都要选单位）。"""
    out = {}  # type: Dict[int, str]
    for unit in view["own_units"]:
        out[int(unit["id"])] = "%s（%s · %s · %s · HP %d/%d · XP %d · RP %d）" % (
            unit["name"], type_text(unit["types"]), ROLE_NAMES.get(unit["role"], unit["role"]),
            LIFE_NAMES.get(unit["life"], unit["life"]),
            unit["hp"], unit["max_hp"], unit["xp"], unit["rp"])
    return out


def unit_line(unit: Dict[str, Any]) -> str:
    """全知视图里一只单位的一行说明。"""
    return "%s · %s · %s · HP %d/%d · XP %d · RP %d" % (
        unit["name"], side_name(int(unit["owner"])), LIFE_TEXT.get(unit["life"], unit["life"]), int(unit["hp"]),
        int(unit["max_hp"]), int(unit["xp"]), int(unit["rp"]))


LIFE_TEXT = {"ACTIVE": "存活", "DORMANT": "休眠", "DEFEATED": "击倒"}


def spectator_tile_lines(spec: Dict[str, Any], tile: int) -> List[str]:
    """全知视角下这一格的真实情况：地形、控制、场地、暗格里的内容、站在上面的单位。"""
    info = spec["tiles"][tile]
    lines = ["%s · %s" % (tile_name(tile), TERRAIN_NAMES.get(info["terrain"], info["terrain"]))]
    if info["claim_owner"] is not None:
        lines.append("控制：" + side_name(info["claim_owner"]))
    if info["field"]:
        lines.append("场地：" + FIELD_NAMES.get(str(info["field"]["kind"]), str(info["field"]["kind"])))
    content = info.get("content")
    if content:
        kind = str(content["kind"])
        unit = next((u for u in spec["units"] if int(u["id"]) == int(content.get("unit", -1))), None)
        if kind == "item":
            card_id = str(content.get("item"))
            cards = get_registry().cards
            lines.append("暗格内容：道具「%s」" % (cards[card_id].name if card_id in cards else card_id))
        elif unit is not None:
            lines.append("暗格内容：休眠的 %s（%s）" % (unit["name"], side_name(int(unit["owner"]))))
        else:
            lines.append("暗格内容：" + KIND_TEXT.get(kind, kind))
    occupant = info["occupant"]
    if occupant is not None:
        standing = next((u for u in spec["units"] if int(u["id"]) == int(occupant)), None)
        if standing is not None:
            lines.append(unit_line(standing))
    return lines


def debug_overlay(spec: Dict[str, Any], model: BoardModel) -> Tuple[Dict[int, str], List[Tuple[int, str, int]]]:
    """全图调试（开发菜单）在玩家视角的板面上另外标出来的东西：暗格里真实的内容、
    这个观看者还不知道的单位在哪里。返回 (格 → 角标文字, [(格, 名字, 阵营)])。"""
    labels = {}  # type: Dict[int, str]
    hidden = []  # type: List[Tuple[int, str, int]]
    for info in spec["tiles"]:
        content = info.get("content")
        if not content:
            continue
        kind = str(content["kind"])
        if kind == "dormant_unit":
            unit = next((u for u in spec["units"] if int(u["id"]) == int(content["unit"])), None)
            labels[int(info["id"])] = "隐·%s" % (unit["name"] if unit else "?")
        elif kind == "item":
            card_id = str(content.get("item"))
            cards = get_registry().cards
            labels[int(info["id"])] = "隐·" + (cards[card_id].name if card_id in cards else "道具")
        else:
            labels[int(info["id"])] = "隐·" + KIND_TEXT.get(kind, kind)
    for unit in spec["units"]:
        if unit["life"] == "DEFEATED" or unit["position"] is None:
            continue
        if model.unit_at(int(unit["position"])) is None:
            hidden.append((int(unit["position"]), unit["name"], int(unit["owner"])))
    return labels, hidden
