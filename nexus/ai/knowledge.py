"""AI 对局面的理解，全部由 PlayerView 与公开定义推出（每个决策新建一个 ``Board``）：

- ``danger``      站在某一格时会受到的已知威胁（可见敌人下一轮能打到的最多伤害）
- ``distances``   到各格的步数估计
- ``content_odds`` 暗格里是什么的概率：公开的放置数量作先验，L1 线索作似然，L2+ 直接已知
- ``goal``        每个单位当前的目标格（唤醒伙伴 > 占领 / 争夺遗迹 > 未探索的暗格 > 攻击位置）
- ``block_tiles`` 站到这些格的四邻，敌方宣言就会失效
"""

from typing import Any, Dict, Optional, Tuple

from ..core.actions import CommandOption
from ..core.constants import manhattan, neighbors, tile_y, within
from ..core.engine.forecast import damage_estimate
from ..core.enums import ElementType, SkillShape
from . import nav
from .base import AgentContext
from .weights import Weights

CATEGORIES = ("item", "fragment", "rift", "trap", "partner", "enemy", "empty")
_TRAP_KINDS = ("danger", "voltorb", "decoy")


class Board(object):
    def __init__(self, context: AgentContext, weights: Weights) -> None:
        view = context.view
        self.view = view
        self.defs = context.defs
        self.w = weights
        self.tiles = view["tiles"]
        self.grid = nav.Grid(self.tiles)
        self.me = int(view["meta"]["viewer"])
        self.foe = 1 - self.me
        self.you = view["you"]
        self.opponent = view["opponent"]
        self.units = [u for u in view["own_units"] if u["life"] == "ACTIVE" and u["position"] is not None]
        self.partners = [u for u in view["own_units"] if u["life"] == "DORMANT" and u["position"] is not None]
        self.enemies = [e for e in view["enemy_units"]
                        if not e["defeated"] and e["visible"] and e["position"] is not None]
        rules = self.defs.ruleset
        self.relics = tuple(int(t) for t in rules.relic_tiles)
        self.central = int(rules.central_relic_tile)
        self.cores = tuple(int(t) for t in rules.core_tiles)
        self._dist = {}  # type: Dict[int, Dict[int, int]]
        self._goal_dist = {}  # type: Dict[int, Dict[int, int]]
        self._profiles = {}  # type: Dict[str, Dict[str, Any]]
        self._danger = {}  # type: Dict[Any, int]
        self._goals = {}  # type: Dict[int, Optional[Tuple[int, int]]]
        self._priors = self._build_priors()
        self._central_rows = [int(r) for r in rules.deploy["central_rows"]]
        self.block_tiles = self._declaration_blocks()
        self.ace_token = self._ace_token()

    # ------------------------------------------------------------------ 暗格内容
    def _build_priors(self) -> Dict[str, Dict[str, float]]:
        """三类区域的先验：己方前三行、对方前三行、第 4 / 6 行。数量来自规则书 §2.2。"""
        w = self.w
        half = float(w.dark_tiles_half)
        home = dict((k, 0.0) for k in CATEGORIES)
        mine = w.table("home_contents")
        home["partner"] = float(mine["partner"]) / half
        for key in ("item", "fragment", "trap", "rift"):
            home[key] = float(mine[key]) / half
        home["enemy"] = 0.0
        home["empty"] = max(0.0, 1.0 - sum(home.values()))
        theirs = dict(home)
        theirs["enemy"], theirs["partner"] = home["partner"], 0.0
        central = dict((k, 0.0) for k in CATEGORIES)
        each = float(w.central_partners_each_side) / float(w.dark_tiles_central_rows)
        central["partner"] = each
        central["enemy"] = each
        central["empty"] = max(0.0, 1.0 - 2.0 * each)
        return {"own": home, "foe": theirs, "mid": central}

    def prior(self, tile: int) -> Dict[str, float]:
        """按公开的放置规则（规则书 §2.2）取这一格所在区域的先验。"""
        y = tile_y(tile)
        if y in self._central_rows:
            return self._priors["mid"]
        own_top = min(self.defs.ruleset.home_rows(self.me)) == 0
        if y <= 2:
            return self._priors["own"] if own_top else self._priors["foe"]
        if y >= 6:
            return self._priors["foe"] if own_top else self._priors["own"]
        return self._priors["mid"]

    def content_odds(self, tile: int) -> Dict[str, float]:
        """该暗格里各类内容的概率（和为 1）。"""
        info = self.tiles[tile]
        if info["own_unit"] is not None:
            return {"partner": 1.0}                     # 已定位的己方休眠伙伴就在这一格
        intel = info.get("intel")
        if intel:
            kind = intel.get("kind")
            if kind in _TRAP_KINDS:
                return {"trap": 1.0}
            if kind == "item":
                return {"item": 1.0}
            if kind == "fragment":
                return {"fragment": 1.0}
            if kind == "rift":
                return {"rift": 1.0}
            if kind == "dormant_unit":
                return {"enemy": 1.0} if intel.get("unit_token") else {"partner": 1.0}
        odds = dict(self.prior(tile))
        if intel and intel.get("level") == "L1":
            for key, factor in self.w.table("clue_likelihood").get(str(intel.get("clue")), {}).items():
                odds[key] = odds.get(key, 0.0) * float(factor)
        total = sum(odds.values())
        if total <= 0:
            return {"empty": 1.0}
        return dict((key, value / total) for key, value in odds.items())

    def _content_values(self) -> Dict[str, float]:
        w = self.w
        hand_full = len(self.you["hand"]) >= int(self.view["meta"]["hand_limit"])
        return {"item": 1.0 if hand_full else float(w.item_value), "fragment": float(w.fragment_value),
                "rift": 10.0 if self.you["extra_rift_taken"] else float(w.rift_value),
                "trap": float(w.trap_value), "partner": float(w.awaken),
                "enemy": float(w.enemy_info_value), "empty": float(w.empty_tile)}

    def explore_value(self, tile: int) -> float:
        """探索这一格的期望收益。"""
        values = self._content_values()
        return sum(odds * values[key] for key, odds in self.content_odds(tile).items())

    def unknown_hit_value(self, tile: int) -> Tuple[float, float]:
        """攻击一个未知格：返回 (不含"敌方休眠单位"的期望, 命中敌方休眠单位的概率)。"""
        values = self._content_values()
        rules = self.defs.ruleset
        plain = 0.0
        chance = 0.0
        for key, odds in self.content_odds(tile).items():
            if key == "enemy":
                chance = odds
            elif key == "item":
                plain -= odds * values["item"]               # 道具被破坏
            elif key == "fragment":
                plain -= odds * values["fragment"]           # 成长资源被破坏
            elif key == "trap":
                plain += odds * (float(self.w.trap_risk) - float(self.w.damage) * float(rules.voltorb_damage))
            elif key == "empty":
                plain += odds * values["empty"]
        return plain, chance

    # ------------------------------------------------------------------ 威胁
    def enemy_profile(self, enemy: Dict[str, Any]) -> Dict[str, Any]:
        """可见敌人的进攻能力：移动格数与每种攻击 (属性, 威力合计, 射程)。身份未知时按定位取先验。"""
        token = enemy["token"]
        cached = self._profiles.get(token)
        if cached is not None:
            return cached
        stats = enemy.get("stats")
        if stats:
            atk, mov = int(stats["atk"]), int(stats["mov"])
        else:
            atk, mov = 2, (3 if enemy.get("role") == "speed" else 2)
        attacks = [("normal", atk, 1)]                       # 强袭
        for skill_id in enemy.get("skills") or []:
            skill = self.defs.skills.get(skill_id)
            if skill is None or not skill.is_damage:
                continue
            reach = int(skill.range) if skill.shape in (SkillShape.LINE, SkillShape.TARGET,
                                                        SkillShape.AREA) else 1
            element = skill.element.name.lower() if skill.element is not None else "normal"
            attacks.append((element, atk + skill.damage_power, reach))
        if not stats:
            attacks.append(("normal", atk + 1, 3))           # 不知道技能：假设有一个直线威力 1 的
        profile = {"mov": mov, "attacks": attacks, "reach": max(a[2] for a in attacks)}
        self._profiles[token] = profile
        return profile

    def threat(self, enemy: Dict[str, Any], tile: int, unit: Dict[str, Any]) -> int:
        """该敌人下一轮对站在 tile 的这个单位，一次最多能造成多少伤害（够不着或全免疫为 0）。"""
        profile = self.enemy_profile(enemy)
        dist = manhattan(int(enemy["position"]), tile)
        mine = [ElementType[str(t).upper()] for t in unit["types"]]
        best = 0
        for name, power, reach in profile["attacks"]:
            if dist > profile["mov"] + reach + 1:
                continue
            element = ElementType[name.upper()]
            if self.defs.type_chart.is_immune(element, mine):
                continue
            dealt = power - int(unit["arm"]) + self.defs.type_chart.modifier(element, mine)
            best = max(best, dealt)
        return max(1, best) if best > 0 else 0

    def danger(self, tile: int, unit: Dict[str, Any]) -> int:
        """已知威胁：最靠近的两个敌人各按两次攻击计。"""
        key = (int(unit["id"]), tile)
        cached = self._danger.get(key)
        if cached is None:
            threats = sorted((self.threat(e, tile, unit) for e in self.enemies), reverse=True)[:2]
            cached = 2 * sum(threats)
            self._danger[key] = cached
        return cached

    def lethal(self, tile: int, unit: Dict[str, Any], hp: Optional[int] = None) -> bool:
        life = int(unit["hp"]) if hp is None else int(hp)
        return self.danger(tile, unit) >= life + int(unit["shield"])

    # ------------------------------------------------------------------ 步数与目标
    def distances(self, unit: Dict[str, Any]) -> Dict[int, int]:
        uid = int(unit["id"])
        table = self._dist.get(uid)
        if table is None:
            table = nav.distances(unit, self.grid)
            self._dist[uid] = table
        return table

    def goal_distances(self, unit: Dict[str, Any]) -> Optional[Dict[int, int]]:
        """从目标格出发的步数估计（用来判断"往哪儿走是靠近目标"）。没有目标返回 None。"""
        goal = self.goal(unit)
        if goal is None:
            return None
        uid = int(unit["id"])
        table = self._goal_dist.get(uid)
        if table is None:
            table = nav.distances(unit, self.grid, start=goal[0], ignore=int(unit["position"]))
            self._goal_dist[uid] = table
        return table

    def best_hit(self, unit: Dict[str, Any], enemy: Dict[str, Any]) -> Tuple[int, int]:
        """该单位用自己的技能对可见敌人最好的一下：(估计伤害, 所需射程)。打不到返回 (0, 0)。"""
        best_dmg, best_reach = 0, 0
        for skill in unit["skills"]:
            if not skill["is_damage"] or skill["is_delayed"] or skill["shape"] in ("self", "global"):
                continue
            estimate = damage_estimate(self.view, self.defs, unit, skill, enemy)
            if estimate is None or estimate["immune"] or estimate["guarded"]:
                continue
            dmg = (estimate["min"] + estimate["max"]) // 2
            if estimate["hp"] is not None:
                dmg = min(dmg, int(estimate["hp"]))
            reach = int(skill["range"]) + (1 if skill["shape"] == "area" else 0)
            if dmg > best_dmg or (dmg == best_dmg and best_dmg > 0 and reach > best_reach):
                best_dmg, best_reach = dmg, max(1, reach)
        return best_dmg, best_reach

    def goal(self, unit: Dict[str, Any]) -> Optional[Tuple[int, int]]:
        """这个单位的目标格与它的价值：在候选里取 价值 ÷ (1 + 距离) 最大的一个。"""
        uid = int(unit["id"])
        if uid in self._goals:
            return self._goals[uid]
        w = self.w
        dist = self.distances(unit)
        best = None  # type: Optional[Tuple[int, int]]
        top = 0.0

        def consider(tile: int, value: float) -> None:
            nonlocal best, top
            steps = dist.get(tile)
            if steps is None or value <= 0 or not self.grid.free(unit, tile):
                return
            score = value / (1.0 + steps)
            if score > top + 1e-9:
                best, top = (tile, int(value)), score

        for partner in self.partners:
            for tile in neighbors(int(partner["position"])):
                consider(tile, float(w.awaken) + int(partner["hp"]))
        for relic in self.relics:
            owner = self.tiles[relic]["claim_owner"]
            if owner != self.me:
                consider(relic, float(w.relic) + (float(w.central_relic_bonus) if relic == self.central else 0.0))
            if owner == self.foe:                       # 站到对手控制的遗迹旁：争议，不再为他累积 CP
                for tile in neighbors(relic):
                    consider(tile, float(w.contest_relic) + self.block_tiles.get(relic, 0.0))
        enemy_core, own_core = self.cores[self.foe], self.cores[self.me]
        if self.tiles[enemy_core]["claim_owner"] != self.me:
            consider(enemy_core, float(w.relic) + float(w.enemy_core_bonus))
        if own_core in self.block_tiles:                # 敌方压制宣言：敌人站在我的核心上
            consider(own_core, float(w.contest_relic) + float(w.block_declaration))
            for tile in neighbors(own_core):            # 站到核心旁（或夺回核心）即可打破
                consider(tile, float(w.contest_relic) + float(w.block_declaration))
        for tile in sorted(self.grid.unknown):          # 未探索的暗格：站到它旁边就能探索
            value = self.explore_value(tile)
            if value >= float(w.scout_info):
                for adjacent in neighbors(tile):
                    consider(adjacent, value)
        limit = int(self.defs.ruleset.damage_action_limit)
        if int(unit["damage_actions"]) < limit:
            for enemy in self.enemies:
                dmg, reach = self.best_hit(unit, enemy)
                if dmg <= 0:
                    continue
                for tile in within(int(enemy["position"]), reach):
                    consider(tile, float(w.damage) * dmg)
        self._goals[uid] = best
        return best

    # ------------------------------------------------------------------ 反制敌方宣言
    def _declaration_blocks(self) -> Dict[int, float]:
        """站到这些格的四邻（或格上）就能让敌方宣言当场失效：宣言路线的维持条件里哪一条能被一步打破。"""
        decl = self.opponent["declaration"]
        if not decl:
            return {}
        route = decl["route"]
        held = [r for r in self.relics if self.tiles[r]["claim_owner"] == self.foe]
        if route == "ace":
            tile = decl.get("required_tile_id")
            tiles = [int(tile)] if tile is not None and self.tiles[int(tile)]["claim_owner"] == self.foe else []
        elif route == "hegemony":
            tiles = held if len(held) == 2 else []       # 控制三座时，一步只能争到一座
        elif route == "resonance":
            tiles = held if len(held) == 1 else []       # 需要至少一座稳定遗迹
        elif route == "suppression":
            core = self.cores[self.me]
            tiles = [core] if self.tiles[core]["claim_owner"] == self.foe else []
        else:
            tiles = []
        return dict((tile, float(self.w.block_declaration)) for tile in tiles)

    def _ace_token(self) -> Optional[str]:
        """敌方王牌宣言的目标在本人视角下的令牌（宣言及目标对双方公开）。"""
        decl = self.opponent["declaration"]
        if not decl or decl["route"] != "ace" or decl.get("target_unit_id") is None:
            return None
        for entry in self.opponent["roster"]:
            if entry["unit_id"] == decl["target_unit_id"]:
                return entry["token"]
        return None

    def contest_bonus(self, tile: int, unit: Dict[str, Any]) -> float:
        """单位站到 tile 后，能靠"四邻有敌人"打破的敌方宣言的收益；守不住就打折扣。"""
        bonus = 0.0
        for key, value in self.block_tiles.items():
            if tile == key or manhattan(tile, key) == 1:
                bonus += value
        if bonus and self.lethal(tile, unit):
            bonus *= 0.25
        return bonus

    def unit_of(self, option: CommandOption) -> Optional[Dict[str, Any]]:
        uid = option.action.unit_id
        for unit in self.view["own_units"]:
            if unit["id"] == uid:
                return unit
        return None
