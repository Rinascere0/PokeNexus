"""数据注册表：读取 8 个 JSON、逐项校验、冻结为只读定义、计算 rulesetHash。

启动即校验，任一失败抛 ``DataError``——不允许带病运行。
校验内容：ID 唯一、引用存在、进化无环（每形态恰一个前驱且阶段递增）、数值非负、
地图 81 格、牌库数量 40、基础单位 12、进化技能可解析、每池强化至少 3 个。

``rulesetHash`` = 对 8 个文件的规范化 JSON（键排序）逐个 SHA256 后再拼接哈希。
空白与键顺序的变化不影响它；任何数值变化都会改变它，旧存档与回放随之拒绝加载。
"""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..constants import TILE_COUNT, tile_id
from ..enums import ElementType, Role, Terrain
from .defs import AugmentDef, FusionDef, MapDef, TypeChart
from .ruleset import DataError, Ruleset
from .validate import check, enum_or_fail, parse_skills, validate_ruleset
from .validate_content import parse_cards, parse_species

FILES = (
    "augments.json", "cards.json", "fusions.json", "map_standard.json",
    "ruleset.json", "skills.json", "species.json", "type_chart.json",
)

TERRAIN_SYMBOLS = {
    ".": Terrain.PLAIN, "G": Terrain.GRASS, "H": Terrain.HIGH, "W": Terrain.WATER,
    "B": Terrain.BRIDGE, "R": Terrain.RELIC, "K": Terrain.CORE, "X": Terrain.WALL,
}


def default_data_dir() -> Path:
    return Path(__file__).resolve().parent / "json"


def canonical_json(parsed: Any) -> bytes:
    return json.dumps(parsed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class DataRegistry(object):
    """全部规则定义。加载完成后只读。"""

    __slots__ = (
        "data_dir", "ruleset_hash", "ruleset", "type_chart", "skills", "species",
        "base_species_ids", "cards", "map_items", "augments", "augment_ids_by_tier",
        "fusions", "map", "terrain",
    )

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else default_data_dir()
        raw, self.ruleset_hash = self._read_files()
        self.ruleset = Ruleset(raw["ruleset.json"])
        validate_ruleset(raw["ruleset.json"], self.ruleset)
        self.type_chart = TypeChart(raw["type_chart.json"])
        self._validate_type_chart(raw["type_chart.json"])
        self.skills = parse_skills(raw["skills.json"], self.type_chart)
        self.species, self.base_species_ids = parse_species(raw["species.json"], self.skills, self.ruleset)
        self.cards, self.map_items = parse_cards(raw["cards.json"], self.skills, self.ruleset)
        self._check_skills_all_used()
        self.augments, self.augment_ids_by_tier = self._parse_augments(raw["augments.json"])
        self.fusions = self._parse_fusions(raw["fusions.json"])
        self.map, self.terrain = self._parse_map(raw["map_standard.json"])

    @classmethod
    def load(cls, data_dir: Optional[Path] = None) -> "DataRegistry":
        return cls(data_dir)

    # ------------------------------------------------------------------ 文件
    def _read_files(self) -> Tuple[Dict[str, Any], str]:
        raw = {}  # type: Dict[str, Any]
        digests = []
        for name in sorted(FILES):
            path = self.data_dir / name
            try:
                text = path.read_text(encoding="utf-8")
            except OSError as exc:
                raise DataError("无法读取数据文件 %s：%s" % (path, exc))
            try:
                parsed = json.loads(text)
            except ValueError as exc:
                raise DataError("%s 不是合法 JSON：%s" % (name, exc))
            raw[name] = parsed
            digests.append(hashlib.sha256(name.encode("utf-8") + b"\0" + canonical_json(parsed)).hexdigest())
        return raw, hashlib.sha256("".join(digests).encode("ascii")).hexdigest()

    # ------------------------------------------------------------------ 属性表
    def _validate_type_chart(self, raw: Dict[str, Any]) -> None:
        check(isinstance(raw, dict), "type_chart.json 必须是对象")
        count = 0
        for attack_name, row in raw.items():
            if str(attack_name).startswith("_"):
                continue
            enum_or_fail(ElementType, attack_name, "type_chart.%s" % attack_name)
            check(isinstance(row, dict), "type_chart.%s 必须是对象" % attack_name)
            for key in ("super", "resist", "immune"):
                for name in row.get(key, []):
                    enum_or_fail(ElementType, name, "type_chart.%s.%s" % (attack_name, key))
            count += 1
        check(count > 0, "type_chart.json 为空")

    # ------------------------------------------------------------------ 强化 / 融合
    def _parse_augments(self, raw: Dict[str, Any]) -> Tuple[Dict[str, AugmentDef], Dict[str, List[str]]]:
        check(isinstance(raw, dict) and isinstance(raw.get("augments"), list), "augments.json 需要 augments 数组")
        augments = {}  # type: Dict[str, AugmentDef]
        by_tier = dict((tier, []) for tier in self.ruleset.augment_tiers)  # type: Dict[str, List[str]]
        for item in raw["augments"]:
            aid = item.get("id") if isinstance(item, dict) else None
            check(isinstance(aid, str) and aid != "" and aid not in augments,
                  "augments.json：ID 非法或重复 %r" % (aid,))
            w = "augment[%s]" % aid
            tier = str(item.get("tier", ""))
            check(tier in by_tier, w + ".tier 非法：%r" % (tier,))
            designate = int(item.get("designate", 0))
            check(designate in (0, 1, 2), w + ".designate 只能是 0/1/2")
            check(item.get("handler") == aid, w + ".handler 必须等于其 ID")
            check(isinstance(item.get("desc"), str) and item["desc"].strip() != "", w + " 缺少 desc（给玩家看的说明）")
            augments[aid] = AugmentDef(
                id=aid, name=str(item["name"]), tier=tier, handler=str(item["handler"]),
                designate=designate, desc=item["desc"], ai_value=float(item.get("ai_value", 0)),
            )
            by_tier[tier].append(aid)
        for tier, ids in by_tier.items():
            check(len(ids) >= self.ruleset.augment_candidates,
                  "强化池 %s 至少需要 %d 个，实际 %d" % (tier, self.ruleset.augment_candidates, len(ids)))
        return augments, by_tier

    def _parse_fusions(self, raw: Dict[str, Any]) -> Dict[str, FusionDef]:
        check(isinstance(raw, dict) and isinstance(raw.get("fusions"), list), "fusions.json 需要 fusions 数组")
        valid_tags = set(n.lower() for n in ElementType.__members__) | set(r.lower() for r in Role.__members__)
        fusions = {}  # type: Dict[str, FusionDef]
        for item in raw["fusions"]:
            fid = item.get("id") if isinstance(item, dict) else None
            check(isinstance(fid, str) and fid != "" and fid not in fusions,
                  "fusions.json：ID 非法或重复 %r" % (fid,))
            w = "fusion[%s]" % fid
            requires = item.get("requires")
            check(isinstance(requires, list) and len(requires) == 2, w + ".requires 必须是两组")
            groups = []
            for group in requires:
                check(isinstance(group, list), w + ".requires 的每一组必须是数组")
                for tag in group:
                    check(str(tag).lower() in valid_tags, w + " 含未知标签 %r" % (tag,))
                groups.append(tuple(str(tag).lower() for tag in group))
            check(item.get("handler") == fid, w + ".handler 必须等于其 ID")
            check(isinstance(item.get("desc"), str) and item["desc"].strip() != "", w + " 缺少 desc（给玩家看的效果说明）")
            fusions[fid] = FusionDef(id=fid, name=str(item["name"]), handler=str(item["handler"]),
                                     requires=(groups[0], groups[1]), desc=item["desc"])
        return fusions

    # ------------------------------------------------------------------ 地图
    def _parse_map(self, raw: Dict[str, Any]) -> Tuple[MapDef, Tuple[Terrain, ...]]:
        check(isinstance(raw, dict), "map_standard.json 必须是对象")
        rows = raw.get("rows")
        size = self.ruleset.board_size
        check(isinstance(rows, list) and len(rows) == size, "地图必须有 %d 行" % size)
        grid = []  # type: List[Terrain]
        for row in rows:
            tokens = str(row).split()
            check(len(tokens) == size, "地图每行必须有 %d 个符号：%r" % (size, row))
            for token in tokens:
                check(token in TERRAIN_SYMBOLS, "地图含未知符号 %r" % (token,))
                grid.append(TERRAIN_SYMBOLS[token])
        check(len(grid) == TILE_COUNT, "地图必须恰有 %d 格" % TILE_COUNT)
        relics = tuple(tile_id(idx % size, idx // size) for idx, t in enumerate(grid) if t == Terrain.RELIC)
        cores = tuple(tile_id(idx % size, idx // size) for idx, t in enumerate(grid) if t == Terrain.CORE)
        check(relics == tuple(int(t) for t in self.ruleset.relic_tiles),
              "地图上的遗迹 %r 与规则集 relic_tiles %r 不符" % (relics, self.ruleset.relic_tiles))
        check(cores == tuple(int(t) for t in self.ruleset.core_tiles),
              "地图上的核心 %r 与规则集 core_tiles %r 不符" % (cores, self.ruleset.core_tiles))
        return MapDef(id=str(raw["id"]), name=str(raw.get("name", "")), rows=tuple(str(r) for r in rows)), tuple(grid)

    # ------------------------------------------------------------------ 交叉检查
    def _check_skills_all_used(self) -> None:
        """每个技能都必须被某个形态的技能表或某张学习机引用（没有孤儿技能）。"""
        used = set()  # type: set
        for sp in self.species.values():
            used.update(sp.skills)
            for evo in sp.evolutions:
                used.add(evo.new_skill)
        for card in self.cards.values():
            if card.teach:
                used.add(card.teach)
        orphans = sorted(sid for sid in self.skills if sid not in used)
        check(not orphans, "没有任何宝可梦或学习机使用这些技能：%r" % (orphans,))
