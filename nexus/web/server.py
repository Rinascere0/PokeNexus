"""网页端的 HTTP 服务（标准库，不依赖 Qt）：页面、接口与棋子图。

接口（全部 JSON；状态 GET，动作 POST）：
- ``GET  /api/state``          当前会话快照（状态、当前观看者的投影、带编号的合法命令表、战报……）
- ``GET  /api/names``          规则数据的公开中文名字表（技能、属性、定位、移动、卡牌），页面启动拉一次
- ``POST /api/new``            开新对局：``{"mode": "ai"|"hotseat"|"watch", "human_side": 0|1,
  "intercept": true, "seed": 整数或不给}``
- ``POST /api/action``         提交一份合法命令：``{"id": 编号, "revision": 当前局面的修订号}``
- ``POST /api/present_done``   "你选中了…"上点了知道了
- ``POST /api/handoff``        交接遮罩上点了继续
- ``POST /api/leave``          离开这一局回到主菜单（对局不保存）
- ``GET  /img/pkm/<id>.gif``   棋子动图（素材仓里的原文件，浏览器自己解码）
- ``GET  /img/icon/<id>.png``  小图标（icon.zip 里的原文件）
- ``GET  /static/<文件>``      页面、样式与脚本

同一时刻只有一个会话：``/api/new`` 换掉旧的（旧会话的线程随 ``close()`` 停掉）。
默认只绑 127.0.0.1：这是坐在本机玩的服务，要放到局域网里再用 ``--host 0.0.0.0``。
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from ..core.data.registry import DataRegistry
from .assets import WebAssets
from .session import GameSession, public_names

STATIC = Path(__file__).resolve().parent / "static"
MIME = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
        "js": "text/javascript; charset=utf-8", "gif": "image/gif", "png": "image/png"}
MAX_BODY = 64 * 1024


class WebServer(ThreadingHTTPServer):
    """持有注册表、素材与会话的 HTTP 服务器；``daemon_threads`` 让关掉时不用等线程。"""

    daemon_threads = True

    def __init__(self, address: Tuple[str, int], registry: DataRegistry, ai_delay: float = 0.35) -> None:
        super().__init__(address, Handler)
        self.registry = registry
        self.assets = WebAssets(sorted(registry.species))
        self.names = public_names(registry)
        self.ai_delay = ai_delay
        self.session = None  # type: Optional[GameSession]

    def new_session(self, setup: Dict[str, Any]) -> None:
        """换新对局：旧会话的线程停掉，再开新的。启动参数里的固定 seed（``--seed``）在这里塞进去。"""
        old, self.session = self.session, None
        if old is not None:
            old.close()
        if int(getattr(self, "default_seed", 0) or 0) > 0 and not setup.get("seed"):
            setup["seed"] = int(getattr(self, "default_seed"))
        self.session = GameSession(self.registry, setup=setup, ai_delay=self.ai_delay)

    def drop_session(self) -> None:
        """离开这一局、回到主菜单：旧会话的线程停掉，状态回到 IDLE（没有对局）。"""
        old, self.session = self.session, None
        if old is not None:
            old.close()


class Handler(BaseHTTPRequestHandler):
    server = None  # type: WebServer

    def log_message(self, _format: str, *_args) -> None:  # type: ignore[override]
        pass                                    # 逐条访问日志不上屏；出错走 _error

    # ------------------------------------------------------------------ GET
    def do_GET(self) -> None:  # 基类的方法名就是小写 do_GET
        path = self.path.split("?", 1)[0]
        if path == "/":
            path = "/static/index.html"
        if path.startswith("/static/"):
            self._static(path[len("/static/"):])
        elif path.startswith("/img/pkm/"):
            self._image("piece", path[len("/img/pkm/"):])
        elif path.startswith("/img/icon/"):
            self._image("icon", path[len("/img/icon/"):])
        elif path == "/api/state":
            self._json(self._session_data())
        elif path == "/api/names":
            self._json(self.server.names)
        else:
            self._error(404, "没有这个地址")
        return

    # ------------------------------------------------------------------ POST
    def do_POST(self) -> None:  # 基类的方法名就是小写 do_POST
        path = self.path.split("?", 1)[0]
        body = self._body()
        if body is None:
            return
        server = self.server
        try:
            if path == "/api/new":
                server.new_session(body)
                self._json({"ok": True})
            elif path == "/api/action":
                self._json(self._session_call("submit_option", body))
            elif path == "/api/present_done":
                self._session_call0("present_done")
                self._json({"ok": True})
            elif path == "/api/handoff":
                self._session_call0("confirm_handoff")
                self._json({"ok": True})
            elif path == "/api/leave":
                server.drop_session()
                self._json({"ok": True})
            else:
                self._error(404, "没有这个地址")
        except (RuntimeError, ValueError, TypeError) as exc:
            self._error(409, str(exc))
        return

    # ------------------------------------------------------------------ 应答的小工具
    def _session_data(self) -> Dict[str, Any]:
        session = self.server.session
        if session is None:
            return {"state": "IDLE", "log": [], "notice": ""}
        return session.snapshot()

    def _session_call(self, name: str, body: Dict[str, Any]) -> Dict[str, Any]:
        session = self.server.session
        if session is None:
            return {"ok": False, "error": "还没有对局"}
        if name == "submit_option":
            revision = int(body.get("revision", -1))
            return session.submit_option(str(body.get("id", "")), revision)
        return {"ok": False, "error": "不知道这个动作"}

    def _session_call0(self, name: str) -> None:
        session = self.server.session
        if session is not None:
            getattr(session, name)()

    def _static(self, name: str) -> None:
        path = STATIC / name
        if not name or ".." in name or not path.is_file() or path.suffix[1:] not in MIME:
            self._error(404, "没有这个文件")
            return
        self._bytes(path.read_bytes(), MIME[path.suffix[1:]])

    def _image(self, kind: str, name: str) -> None:
        species = name.rsplit(".", 1)[0] if "." in name else name
        found = self.server.assets.piece(species) if kind == "piece" else self.server.assets.icon(species)
        if found is None:
            self._error(404, "没有这张图")
            return
        self._bytes(found[0], found[1])

    def _body(self) -> Optional[Dict[str, Any]]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self._error(413, "请求太大了")
            return None
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            self._error(400, "请求不是合法的 JSON")
            return None
        return data if isinstance(data, dict) else None

    def _json(self, data: Dict[str, Any]) -> None:
        self._bytes(json.dumps(data, ensure_ascii=False, default=repr).encode("utf-8"),
                    "application/json; charset=utf-8")

    def _bytes(self, data: bytes, mime: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, code: int, text: str) -> None:
        data = json.dumps({"error": text}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> int:
    """``python serve.py`` 的入口：起服务，Ctrl-C 退出。"""
    parser = argparse.ArgumentParser(description="PokéNexus 网页版：起一个本机服务，浏览器打开玩")
    parser.add_argument("--host", default="127.0.0.1", help="绑定的地址（默认 127.0.0.1，放局域网用 0.0.0.0）")
    parser.add_argument("--port", type=int, default=30100, help="端口（默认 30100）")
    parser.add_argument("--ai-delay", type=float, default=0.35, help="AI 两步之间的间隔秒数（默认 0.35）")
    parser.add_argument("--seed", type=int, default=0, help="固定 seed 调试用（不给就每局随机）")
    args = parser.parse_args()
    registry = DataRegistry.load()
    server = WebServer((args.host, args.port), registry, ai_delay=args.ai_delay)
    server.default_seed = int(args.seed)        # type: ignore[attr-defined]
    print("PokéNexus 网页版：http://%s:%d/（素材仓%s）" % (
        args.host, args.port, "已找到" if server.assets.available else "没找到：棋子没有图"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server.session is not None:
            server.session.close()
        server.server_close()
    return 0
