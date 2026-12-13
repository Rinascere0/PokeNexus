"""网页端的服务与会话（T41）：在真实 HTTP 上把对局走完，核对页面能看到什么、不能看到什么。

网页版与桌面版共用同一个控制器：这里的检查对应桌面的几条既有保证——
- 页面只拿到当前观看者的投影：热座下另一位的私密文字（手牌、他选的暗牌）不出现在我的 ``/api/state`` 里，
  交接期间连投影都没有；
- 页面对命令只有"提交编号"一种发言权：revision 过期或编号出界的提交被拒绝，且不改变任何状态；
- 棋子图按 species_id 白名单出（``..`` 一类的路径进不来）；素材仓不在这个检出里时该路由返回 404；
- 服务器模块不拉 Qt：网页服务在没有桌面的机器上也起得来。
"""

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from nexus.presentation.assets import find_assets
from nexus.web.server import WebServer
from tests.helpers import registry

ROOT = Path(__file__).resolve().parents[2]


def _start_server(**kwargs) -> WebServer:
    server = WebServer(("127.0.0.1", 0), registry(), **kwargs)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _get(port: int, path: str):
    with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path)) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def _post(port: int, path: str, body) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data,
                                    headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as resp:
        return json.loads(resp.read().decode("utf-8"))


class WebCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = _start_server(ai_delay=0.0)
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        if cls.server.session is not None:
            cls.server.session.close()
        cls.server.shutdown()
        cls.server.server_close()

    def state(self) -> dict:
        _status, _mime, body = _get(self.port, "/api/state")
        return json.loads(body.decode("utf-8"))

    def act(self, option) -> dict:
        state = self.state()
        return _post(self.port, "/api/action", {"id": option["id"], "revision": state["view"]["meta"]["revision"]})

    def wait_acting(self, limit=4000) -> dict:
        """推进到轮到人（ACTING）或对局结束；播报与交接都替页面点掉。"""
        for _step in range(limit):
            state = self.state()
            if state["state"] == "ACTING":
                return state
            if state["state"] == "FINISHED":
                return state
            if state.get("await") == "present_done":
                _post(self.port, "/api/present_done", {})
                continue
            if state["state"] == "HANDOFF":
                _post(self.port, "/api/handoff", {})
            time.sleep(0.02)
        raise AssertionError("对局在 %d 轮询内没有轮到人" % limit)

    # ------------------------------------------------------------------ 一整局
    def drive_pick(self, state) -> None:
        options = state["options"]
        pick = next(o for o in options if o["kind"] == "DRAFT_PICK")
        self.assertTrue(_post(self.port, "/api/action",
                              {"id": pick["id"], "revision": state["view"]["meta"]["revision"]})["ok"])

    def drive_deploy(self, state) -> None:
        options = state["options"]
        deploy = next(o for o in options if o["kind"] == "DEPLOY")
        self.assertTrue(_post(self.port, "/api/action",
                              {"id": deploy["id"], "revision": state["view"]["meta"]["revision"]})["ok"])

    def drive_battle_step(self, state) -> None:
        options = state["options"]
        choices = [o for o in options if o["kind"] == "CHOOSE"]
        if choices:
            skip = next((o for o in choices if o["choice_ids"] == ["skip"]), None)
            chosen = skip or choices[0]
        else:
            chosen = next(o for o in options if o["kind"] == "END")
        self.assertTrue(_post(self.port, "/api/action",
                              {"id": chosen["id"], "revision": state["view"]["meta"]["revision"]})["ok"])

    def test_a_whole_ai_game_reaches_the_result_over_http(self):
        _post(self.port, "/api/new", {"mode": "ai", "human_side": 0, "intercept": True, "seed": 5})
        rounds = 0
        for _step in range(4000):
            state = self.wait_acting()
            if state["state"] == "FINISHED":
                break
            rounds += 1
            phase = state["phase"]
            if phase == "DRAFT":
                self.drive_pick(state)
            elif phase == "DEPLOY":
                self.drive_deploy(state)
            else:
                self.drive_battle_step(state)
        self.assertGreater(rounds, 12)   # 只交 END 也要打满 12 轮
        state = self.state()
        self.assertEqual(state["state"], "FINISHED")
        self.assertTrue(state["result"]["headline"])
        self.assertEqual(len(state["result"]["rosters"]), 2)
        self.assertEqual(len(state["result"]["rosters"][0]), 6)
        self.assertTrue(state["result"]["board"]["tiles"])
        self.assertTrue(state["log"])

    def test_hotseat_holds_back_the_other_sides_private_text(self):
        _post(self.port, "/api/new", {"mode": "hotseat", "intercept": True, "seed": 11})
        seen = set()
        for _step in range(600):
            state = self.wait_acting()
            if state["state"] == "FINISHED":
                break
            seen.add(state["phase"])
            view = state["view"]
            me = int(view["meta"]["viewer"])
            other = 1 - me
            raw = json.dumps(state, ensure_ascii=False)
            theirs = self.server.session.controller.engine.view_for(other)
            mine = json.dumps(view, ensure_ascii=False)
            for card in theirs["you"]["hand"]:                 # 对方的手牌名，除非也在我自己的投影里
                if card["name"] in mine:                       # （同名卡我也有一张），否则不该出现在我的状态里
                    continue
                self.assertNotIn(card["name"], raw, "对方的手牌 %s 泄露给了我" % card["name"])
            for card in view["you"]["hand"]:                   # 反过来：自己的手牌必须真的在屏上
                self.assertIn(card["name"], raw, "自己的手牌 %s 没有显示" % card["name"])
            phase = state["phase"]
            if phase == "DRAFT":
                self.drive_pick(state)
            elif phase == "DEPLOY":
                self.drive_deploy(state)
            else:
                self.drive_battle_step(state)
        self.assertIn("DEPLOY", seen)
        self.assertIn("DRAFT", seen)

    # ------------------------------------------------------------------ 边界
    def test_stale_or_unknown_option_ids_are_refused_without_state_change(self):
        _post(self.port, "/api/new", {"mode": "ai", "human_side": 0, "intercept": True, "seed": 3})
        state = self.wait_acting()
        revision = state["view"]["meta"]["revision"]
        result = _post(self.port, "/api/action", {"id": "9999", "revision": revision})
        self.assertFalse(result["ok"])
        result = _post(self.port, "/api/action", {"id": "0", "revision": revision + 500})
        self.assertFalse(result["ok"])
        after = self.state()
        self.assertEqual(after["view"]["meta"]["revision"], revision)
        self.assertEqual(after["phase"], state["phase"])

    def test_idle_state_and_static_files(self):
        _post(self.port, "/api/new", {"mode": "ai", "seed": 1})
        self.server.session.close()
        self.server.session = None
        state = self.state()
        self.assertEqual(state["state"], "IDLE")
        _status, mime, body = _get(self.port, "/static/index.html")
        self.assertEqual(mime, "text/html; charset=utf-8")
        self.assertIn(b"app.js", body)
        _status, mime, _body = _get(self.port, "/static/style.css")
        self.assertEqual(mime, "text/css; charset=utf-8")
        _status, _mime, body = _get(self.port, "/static/app.js")
        self.assertIn(b"renderBattle", body)

    def test_piece_images_are_whitelisted_by_species(self):
        if find_assets() is None:
            self.skipTest("这台检出没有素材仓（resource/assets），图的路由无从核对")
        species = sorted(self.server.registry.species)[0]
        _status, mime, _body = _get(self.port, "/img/pkm/%s.gif" % species)
        self.assertEqual(mime, "image/gif")
        _status, mime, _body = _get(self.port, "/img/icon/%s.png" % species)
        self.assertEqual(mime, "image/png")
        with self.assertRaises(urllib.error.HTTPError):
            _get(self.port, "/img/pkm/..%2Fbg.png")

    def test_leave_returns_to_idle_and_drops_session(self):
        _post(self.port, "/api/new", {"mode": "ai", "human_side": 0, "seed": 2})
        state = self.wait_acting()
        self.assertEqual(state["phase"], "DRAFT")
        result = _post(self.port, "/api/leave", {})
        self.assertTrue(result["ok"])
        after = self.state()
        self.assertEqual(after["state"], "IDLE")
        self.assertNotIn("view", after)

    def test_public_name_table_and_css_respects_hidden(self):
        _status, _mime, body = _get(self.port, "/api/names")
        names = json.loads(body.decode("utf-8"))
        for table in ("skills", "types", "roles", "movement", "cards", "skill_info"):
            self.assertTrue(names.get(table), "名字表里缺 %s" % table)
        self.assertEqual(len(names["skills"]), len(self.server.registry.skills))
        self.assertEqual(len(names["cards"]), len(self.server.registry.cards))
        self.assertIn("line", names["skill_info"][sorted(names["skill_info"])[0]])
        css = (ROOT / "nexus" / "web" / "static" / "style.css").read_text(encoding="utf-8")
        # 2026-12-13 的黑屏回归钉死：带 display 的 .overlay 绝不能压过 HTML hidden 属性
        self.assertIn("[hidden] { display: none !important; }", css)

    def test_the_web_server_does_not_import_qt(self):
        for path in (ROOT / "nexus" / "web").glob("*.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("PyQt5", source, "%s 把 Qt 拉进了服务器" % path.name)


if __name__ == "__main__":
    unittest.main()
