"""The web server: serves the dashboard and a small JSON API.

Standard library only. The dashboard is plain HTML, CSS and JavaScript, so
an iPad (or any browser on the same network) can use it with nothing to
install, and it works without internet access.

Security notes
--------------
This page can change a live PA system, so anyone who can open it on the
network can use it. Run it only on the church's private network. Setting a
PIN in Settings makes every change require the PIN. Actions that only make
things safer (Hands off, switching away from Auto) never need it.
"""

from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

from app import settings as settings_store
from app.engine import Engine
from app.settings import MODES, Settings

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_BODY = 16 * 1024
PIN_ATTEMPTS = 5
PIN_LOCKOUT_SECONDS = 60.0

# Settings the page may change, with a plain-language name for error messages.
EDITABLE = {
    "x32_host": ("The X32 address", str),
    "stream_matrix": ("The stream matrix", int),
    "mic_device": ("The microphone", "device"),
    "spl_offset_db": ("The calibration offset", "optional_float"),
    "level_limit_db": ("The loudness limit", float),
    "tolerance_db": ("The tolerance", float),
    "persist_seconds": ("The wait before suggesting", float),
    "auto_step_db": ("The automatic step size", float),
    "approved_step_db": ("The approved step size", float),
    "min_interval_s": ("The time between automatic changes", float),
    "eq_max_cut_db": ("The largest EQ cut", float),
    "eq_max_boost_db": ("The largest EQ boost", float),
    "fader_max_down_db": ("The largest volume decrease", float),
    "fader_max_up_db": ("The largest volume increase", float),
    "auto_boost": ("Automatic boosting", bool),
    "access_pin": ("The PIN", str),
}


class SettingsError(ValueError):
    pass


def _coerce(key: str, value: Any) -> Any:
    label, kind = EDITABLE[key]
    try:
        if kind == "optional_float":
            return None if value in (None, "") else float(value)
        if kind == "device":
            return None if value in (None, "") else int(value)
        if kind is bool:
            if isinstance(value, bool):
                return value
            raise ValueError
        if kind is str:
            return "" if value is None else str(value).strip()
        return kind(value)
    except (TypeError, ValueError):
        raise SettingsError(f"{label} is not a valid value.") from None


def _by_channel(value: Any) -> Optional[dict[int, str]]:
    """``{"5": "bass"}`` from the page as ``{5: "bass"}``; None if it isn't that."""
    if not isinstance(value, dict):
        return None
    out = {}
    for key, text in value.items():
        # Length first: int() refuses very long strings with an error.
        if not (len(key) <= 2 and key.isascii() and key.isdigit() and 1 <= int(key) <= 32):
            return None
        if not isinstance(text, str):
            return None
        out[int(key)] = text
    return out


def local_addresses() -> list[str]:
    """Addresses an iPad on the same network could use to reach this computer."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; picks the LAN interface
            found.append(s.getsockname()[0])
    except OSError:
        pass
    return [a for a in found if not a.startswith("127.")]


class DashboardServer:
    def __init__(
        self, engine: Engine, host: str = "0.0.0.0", port: int = 8080,
        config_path: Optional[Path] = None,
    ) -> None:
        self.engine = engine
        self.config_path = config_path
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        server = self

        class Handler(_Handler):
            api = server

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    # ------------------------------------------------------------------ authorisation

    def pin_required(self) -> bool:
        return bool(self.engine.settings.access_pin)

    def locked_out(self, ip: str) -> bool:
        with self._lock:
            now = time.monotonic()
            recent = [t for t in self._failures.get(ip, []) if now - t < PIN_LOCKOUT_SECONDS]
            self._failures[ip] = recent
            return len(recent) >= PIN_ATTEMPTS

    def check_pin(self, ip: str, supplied: str) -> bool:
        pin = self.engine.settings.access_pin
        if not pin:
            return True
        if hmac.compare_digest(supplied.encode(), pin.encode()):
            return True
        with self._lock:
            self._failures.setdefault(ip, []).append(time.monotonic())
        return False

    @staticmethod
    def is_safe_action(action: str, body: dict) -> bool:
        """Actions that can only make things safer never need the PIN."""
        if action == "hands_off":
            return body.get("on") is True
        if action == "mode":
            return body.get("mode") in ("monitor", "suggest")
        if action == "gain_unlock":  # locking the preamp gain again is always safe
            return body.get("on") is False
        if action == "service_step":  # only moves the place marker on the screens
            return True
        if action == "channel_listen":  # pausing puts the console's analyser back
            return body.get("on") is False
        return False

    # ------------------------------------------------------------------ actions

    def state(self) -> dict:
        snap = self.engine.snapshot()
        snap["settings"] = self.engine.settings.public_dict()
        snap["pin_required"] = self.pin_required()
        snap["network_addresses"] = local_addresses()
        return snap

    def devices(self) -> list[dict]:
        try:
            from audio.sources import list_input_devices

            return list_input_devices()
        except Exception:
            return []

    def perform(self, action: str, body: dict) -> tuple[bool, str]:
        e = self.engine
        e.session_log.record_action(action, body)
        if action == "mode":
            mode = body.get("mode")
            ok, message = e.set_mode(mode)
            if ok and mode != "auto":  # Auto is never remembered between sessions
                self._save(self._with(mode=mode))
            return ok, message
        if action == "hands_off":
            e.set_hands_off(bool(body.get("on")))
            return True, ""
        if action == "apply":
            return e.apply(str(body.get("id", "")))
        if action == "dismiss":
            e.dismiss(str(body.get("id", "")))
            return True, ""
        if action == "nudge":
            try:
                delta = float(body.get("delta_db"))
            except (TypeError, ValueError):
                return False, "That amount is not a number."
            return e.nudge(str(body.get("target", "")), delta)
        if action == "revert":
            return e.revert_all()
        if action == "scenario":
            return e.set_scenario(str(body.get("name", "")))
        if action == "settings":
            return self._update_settings(body)
        if action == "channel_setup":
            # The names the page showed, so a list that changed meanwhile isn't confirmed.
            kinds, names = _by_channel(body.get("kinds")), _by_channel(body.get("names"))
            if kinds is None or names is None:
                return False, "That channel list was not valid."
            return e.confirm_channels(kinds, names)
        if action == "channel_listen":
            on = body.get("on")
            if not isinstance(on, bool):
                return False, "Choose pause or resume."
            return e.set_channel_listening(on)
        if action == "channel_fresh":
            n = body.get("n")
            if isinstance(n, bool) or not isinstance(n, int):
                return False, "That channel is not valid."
            return e.offer_fresh(n)
        bank = e.channels
        if action == "channel":
            return bank.set_param("channel", body.get("n"), str(body.get("param", "")), body.get("value"))
        if action == "bus":
            return bank.set_param("bus", body.get("n"), str(body.get("param", "")), body.get("value"))
        if action == "mix":
            key = body.get("key")
            if key not in ("main", "stream"):
                return False, "Unknown mix."
            return bank.set_param(key, None, str(body.get("param", "")), body.get("value"))
        if action == "gain":
            n = body.get("n")
            delta = body.get("delta_db")
            if isinstance(n, bool) or not isinstance(n, int):
                return False, "That channel is not valid."
            if isinstance(delta, bool) or not isinstance(delta, (int, float)):
                return False, "That amount is not a number."
            return bank.nudge_gain(n, float(delta))
        if action == "gain_unlock":
            return bank.unlock_gain(body.get("on") is True)
        if action == "rta_source":
            return bank.set_rta_source(str(body.get("source", "")))
        if action == "service_step":
            step = body.get("step")
            if isinstance(step, bool) or step not in (-1, 1):
                return False, "Choose previous or next."
            if not e.service.move(step):
                return False, "Previous and Next are off while following Services LIVE."
            return True, ""
        if action == "rta_pos":
            return bank.set_rta_position(body.get("post") is True)
        return False, "Unknown action."

    def _with(self, **changes: Any) -> Settings:
        data = self.engine.settings.to_dict()
        data.update(changes)
        return Settings.from_dict(data)

    def _save(self, new: Settings) -> None:
        self.engine.settings.mode = new.mode
        try:
            settings_store.save(self.engine.settings, self.config_path)
        except OSError:
            log.exception("could not save settings")

    def _update_settings(self, patch: dict) -> tuple[bool, str]:
        current = self.engine.settings.to_dict()
        wanted = {}
        for key, value in patch.items():
            if key not in EDITABLE:
                continue
            wanted[key] = _coerce(key, value)
        current.update(wanted)
        new = Settings.from_dict(current)
        for key, value in wanted.items():  # anything the validator reset was out of range
            if getattr(new, key) != value:
                raise SettingsError(f"{EDITABLE[key][0]} is outside the allowed range.")
        if new.access_pin and len(new.access_pin) < 4:
            raise SettingsError("The PIN needs at least 4 characters.")
        old = self.engine.settings
        new.mode = self.engine.mode if self.engine.mode != "auto" else old.mode
        settings_store.save(new, self.config_path)
        self.engine.apply_settings(new)
        self.engine.settings.mode = new.mode
        if new.mic_device != old.mic_device:
            return True, "Saved. Restart the app to use the new microphone."
        return True, "Saved."


class _Handler(BaseHTTPRequestHandler):
    api: DashboardServer
    server_version = "ChurchSoundAI"

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
        log.debug("%s - %s", self.address_string(), fmt % args)

    # ------------------------------------------------------------------ helpers

    def _send(self, status: int, body: bytes, content_type: str, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=300" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

    # ------------------------------------------------------------------ GET

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path == "/api/state":
            return self._json(200, self.api.state())
        if path == "/api/channels":
            selected = selected_bus = None
            for pair in query.split("&"):
                key, _, value = pair.partition("=")
                if key == "n" and value.isdigit() and 1 <= int(value) <= 32:
                    selected = int(value)
                if key == "bus" and value.isdigit() and 1 <= int(value) <= 16:
                    selected_bus = int(value)
            return self._json(200, self.api.engine.channels.snapshot(selected, selected_bus))
        if path == "/api/service":
            return self._json(200, self.api.engine.service.snapshot())
        if path == "/api/live":
            return self._json(200, self.api.engine.channels.live())
        if path == "/api/devices":
            return self._json(200, self.api.devices())
        if path == "/":
            path = "/index.html"
        if path.startswith("/static/"):
            path = path[len("/static"):]
        target = (STATIC_DIR / path.lstrip("/")).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        charset = "; charset=utf-8" if kind.startswith("text/") or kind.endswith("javascript") else ""
        self._send(200, target.read_bytes(), kind + charset)

    # ------------------------------------------------------------------ POST

    def do_POST(self) -> None:
        # Requiring a JSON content type stops other websites from making the
        # browser send commands here (browsers block such cross-site requests).
        if not self.path.startswith("/api/"):
            return self._json(404, {"ok": False, "message": "Not found."})
        if self.headers.get_content_type() != "application/json":
            return self._json(415, {"ok": False, "message": "Send JSON."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self._json(413, {"ok": False, "message": "Request too large."})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"ok": False, "message": "That request was not valid."})

        action = self.path[len("/api/"):]
        ip = self.client_address[0]
        if self.api.pin_required() and not self.api.is_safe_action(action, body):
            if self.api.locked_out(ip):
                return self._json(429, {"ok": False, "message": "Too many wrong PINs. Wait a minute."})
            if not self.api.check_pin(ip, self.headers.get("X-Pin", "")):
                return self._json(401, {"ok": False, "message": "Enter the PIN to do that.",
                                        "pin_required": True})
        try:
            ok, message = self.api.perform(action, body)
        except SettingsError as error:
            return self._json(400, {"ok": False, "message": str(error)})
        except Exception:
            log.exception("action %s failed", action)
            return self._json(500, {"ok": False, "message": "Something went wrong. Nothing was changed."})
        self._json(200, {"ok": ok, "message": message})
