"""A small web server for the dashboard, using only the Python standard library.

It serves the page in app/static and a JSON API. Open it from an iPad, phone or
laptop browser on the same network: http://<booth computer address>:8080

If a PIN is set (--pin), every button press must carry it, so a guest on the
church Wi-Fi can look but can't change anything.
"""

from __future__ import annotations

import hmac
import json
import logging
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ai.engine import AssistantEngine, EngineError

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_BODY = 10_000
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}


class Dashboard:
    def __init__(self, engine: AssistantEngine, host: str = "0.0.0.0", port: int = 8080,
                 room=None, pin: str | None = None):
        self.engine = engine
        self.room = room          # a FakeRoom when simulating, so the page can switch profiles
        self.pin = pin or None
        self.httpd = ThreadingHTTPServer((host, port), self._handler())
        self.httpd.daemon_threads = True
        self.host, self.port = self.httpd.server_address[:2]
        self._thread: threading.Thread | None = None

    def start(self) -> "Dashboard":
        self._thread = threading.Thread(target=self.httpd.serve_forever, name="dashboard", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    # ------------------------------------------------------------------
    def state(self) -> dict:
        state = self.engine.state()
        state["pin_required"] = self.pin is not None
        if self.room is not None and hasattr(self.room, "set_profile"):
            state["source"] = self.room.name
            from audio.synthetic import PROFILES
            state["simulation"] = {"profile": self.room.profile, "profiles": list(PROFILES)}
        return state

    def action(self, path: str, body: dict) -> dict:
        engine = self.engine
        if path == "/api/mode":
            engine.set_mode(body.get("mode", ""))
        elif path == "/api/hands-off":
            engine.hands_off()
        elif match := re.fullmatch(r"/api/suggestions/([0-9a-f]+)/(approve|dismiss)", path):
            suggestion_id, verb = match.groups()
            (engine.approve if verb == "approve" else engine.dismiss)(suggestion_id)
        elif path == "/api/level-target":
            if body.get("action") == "clear":
                engine.clear_level_target()
            else:
                engine.set_level_target()
        elif path == "/api/undo-all":
            engine.undo_all()
        elif path == "/api/starting-point":
            engine.new_starting_point()
        elif path == "/api/room" and self.room is not None:
            self.room.set_profile(body.get("profile", ""))
        elif path == "/api/check-pin":
            pass
        else:
            raise KeyError(path)
        return {"ok": True}

    def _handler(self):
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "SoundAssistant/0.1"

            def log_message(self, fmt, *args):
                log.debug("%s %s", self.address_string(), fmt % args)

            def _send(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, status: int, data: dict) -> None:
                self._send(status, json.dumps(data).encode(), "application/json")

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path == "/api/state":
                    return self._json(HTTPStatus.OK, dashboard.state())
                name = "index.html" if path == "/" else path.lstrip("/")
                file = (STATIC_DIR / name).resolve()
                if (STATIC_DIR.resolve() not in file.parents or not file.is_file()
                        or file.suffix not in CONTENT_TYPES):
                    return self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                self._send(HTTPStatus.OK, file.read_bytes(), CONTENT_TYPES[file.suffix])

            def do_POST(self):
                path = self.path.split("?", 1)[0]
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Too large"})
                if dashboard.pin is not None:
                    given = self.headers.get("X-PIN", "")
                    if not hmac.compare_digest(given.encode(), dashboard.pin.encode()):
                        return self._json(HTTPStatus.FORBIDDEN, {"error": "Enter the PIN to make changes."})
                try:
                    body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    return self._json(HTTPStatus.BAD_REQUEST, {"error": "Bad request"})
                try:
                    return self._json(HTTPStatus.OK, dashboard.action(path, body))
                except KeyError:
                    return self._json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                except (EngineError, ValueError) as error:
                    return self._json(HTTPStatus.CONFLICT, {"error": str(error)})

        return Handler
