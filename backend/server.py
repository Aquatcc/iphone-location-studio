"""本地 HTTP 服务：只监听 127.0.0.1，把设备能力和静态页面串起来。"""
from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

try:
    from . import geo
    from .device import DeviceError, DeviceManager
except ImportError:  # 直接以脚本方式运行
    import geo  # type: ignore
    from device import DeviceError, DeviceManager  # type: ignore

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/svg+xml", ".svg")


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "LocationStudio/1.0"
    protocol_version = "HTTP/1.1"

    manager: DeviceManager
    web_root: str

    # ---------------------------------------------------------------- 基础
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        pass

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    # ---------------------------------------------------------------- 路由
    def _count(self) -> None:
        try:
            self.server.hits += 1  # type: ignore[attr-defined]
        except Exception:
            pass

    def do_GET(self) -> None:  # noqa: N802
        self._count()
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/state":
            query = parse_qs(parsed.query)
            since = int((query.get("since") or ["0"])[0] or 0)
            snapshot = self.manager.snapshot(since)
            snapshot["server"] = {"web_root": self.web_root}
            self._json(snapshot)
            return
        if path == "/api/search":
            query = parse_qs(parsed.query).get("q", [""])[0]
            try:
                self._json({"results": geo.search_places(query)})
            except Exception as exc:  # noqa: BLE001
                self._json({"results": [], "error": str(exc)})
            return
        if path == "/api/health":
            self._json({"ok": True, "hits": getattr(self.server, "hits", 0)})
            return
        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        self._count()
        path = urlparse(self.path).path
        payload = self._body()
        try:
            if path == "/api/refresh":
                op = self.manager.submit("refresh")
            elif path == "/api/connect":
                op = self.manager.submit(
                    "connect",
                    udid=payload.get("udid") or None,
                    wireless=bool(payload.get("wireless")),
                )
            elif path == "/api/pair-remote":
                op = self.manager.submit("pair-remote", udid=payload.get("udid") or None)
            elif path == "/api/disconnect":
                op = self.manager.submit("disconnect")
            elif path == "/api/set":
                lat, lon = float(payload["lat"]), float(payload["lon"])
                if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                    raise ValueError("经纬度超出范围")
                op = self.manager.submit("set", lat=lat, lon=lon)
            elif path == "/api/clear":
                op = self.manager.submit("clear")
            elif path == "/api/reveal-dev-mode":
                op = self.manager.submit("reveal-dev-mode")
            elif path == "/api/dev-mode-status":
                op = self.manager.submit("dev-mode-status")
            else:
                self._json({"error": "not found"}, 404)
                return
        except DeviceError as exc:
            self._json({"error": str(exc)}, 400)
            return
        except (KeyError, TypeError, ValueError) as exc:
            self._json({"error": f"参数错误：{exc}"}, 400)
            return
        self._json({"queued": True, "op": op}, 202)

    # ---------------------------------------------------------------- 静态文件
    def _serve_static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        clean = posixpath.normpath(path.lstrip("/"))
        if clean.startswith("..") or os.path.isabs(clean):
            self._json({"error": "forbidden"}, 403)
            return
        full = os.path.join(self.web_root, *clean.split("/"))
        if not os.path.isfile(full):
            self._json({"error": "not found"}, 404)
            return
        ctype, _ = mimetypes.guess_type(full)
        with open(full, "rb") as handle:
            body = handle.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)


def create_server(web_root: str, manager: DeviceManager, port: int = 0) -> ThreadingHTTPServer:
    handler = type(
        "BoundApiHandler",
        (ApiHandler,),
        {"manager": manager, "web_root": web_root},
    )
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    server.hits = 0  # type: ignore[attr-defined]
    return server


def start_in_thread(server: ThreadingHTTPServer) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, name="http-server", daemon=True)
    thread.start()
    return thread
