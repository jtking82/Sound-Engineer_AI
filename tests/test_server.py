import json
import os
import stat
import urllib.error
import urllib.request

import pytest

from app import settings as settings_store
from app.engine import Engine
from app.server import DashboardServer
from app.settings import Settings
from audio.sources import SyntheticSource


class Web:
    def __init__(self, tmp_path, **settings):
        self.config = tmp_path / "settings.json"
        self.engine = Engine(Settings(**settings), SyntheticSource("balanced"), simulated=True)
        self.server = DashboardServer(self.engine, host="127.0.0.1", port=0, config_path=self.config)
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server.port}"

    def call(self, method, path, body=None, headers=None, content_type="application/json", raw=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None and content_type:
            req.add_header("Content-Type", content_type)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req) as r:
                payload = r.read()
                return r.status, dict(r.headers), payload
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def post(self, action, body=None, **kw):
        status, _, payload = self.call("POST", "/api/" + action, body or {}, **kw)
        return status, json.loads(payload)

    def close(self):
        self.server.stop()


@pytest.fixture
def web(tmp_path):
    made = []

    def factory(**settings):
        w = Web(tmp_path, **settings)
        made.append(w)
        return w

    yield factory
    for w in made:
        w.close()


def test_state_and_page_are_served(web):
    w = web()
    status, headers, payload = w.call("GET", "/api/state")
    state = json.loads(payload)
    assert status == 200 and state["mode"] == "monitor" and state["pin_required"] is False
    assert "access_pin" in state["settings"] and state["settings"]["access_pin"] is False
    for path, kind in (("/", "text/html"), ("/static/app.js", "javascript"), ("/static/app.css", "text/css")):
        status, headers, _ = w.call("GET", path)
        assert status == 200 and kind in headers["Content-Type"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]


@pytest.mark.parametrize("path", ["/static/../engine.py", "/../../etc/passwd", "/static/%2e%2e/engine.py",
                                  "/nonexistent"])
def test_no_files_outside_the_static_folder(web, path):
    assert web().call("GET", path)[0] == 404


def test_other_websites_cannot_send_commands(web):
    w = web()
    # A cross-site form post uses a "simple" content type; those are refused outright.
    for ctype in ("text/plain", "application/x-www-form-urlencoded", None):
        status, _, _ = w.call("POST", "/api/hands_off", raw=b'{"on": true}', content_type=ctype)
        assert status == 415
    assert w.engine.guard.hands_off is False


def test_bad_requests_are_rejected_cleanly(web):
    w = web()
    assert w.call("POST", "/api/mode", raw=b"not json")[0] == 400
    assert w.call("POST", "/api/mode", raw=b"[1,2]")[0] == 400
    assert w.call("POST", "/api/mode", raw=b"x" * 20000)[0] == 413
    status, body = w.post("no_such_action")
    assert status == 200 and body["ok"] is False
    assert w.post("nudge", {"target": "main", "delta_db": "loud"})[1]["ok"] is False


def test_pin_protects_changes_but_never_blocks_safety_actions(web):
    w = web(access_pin="4321", mode="suggest")
    # making things safer never needs the PIN
    assert w.post("hands_off", {"on": True})[1]["ok"] and w.engine.guard.hands_off
    assert w.post("mode", {"mode": "monitor"})[1]["ok"]
    # everything else does
    status, body = w.post("hands_off", {"on": False})
    assert status == 401 and body["pin_required"] and w.engine.guard.hands_off
    assert w.post("mode", {"mode": "auto"})[0] == 401
    assert w.post("hands_off", {"on": False}, headers={"X-Pin": "4321"})[1]["ok"]
    assert not w.engine.guard.hands_off


def test_pin_is_never_sent_to_the_page(web):
    w = web(access_pin="4321")
    text = w.call("GET", "/api/state")[2].decode()
    assert "4321" not in text


def test_wrong_pins_lock_out_guessing(web):
    w = web(access_pin="4321")
    codes = [w.post("revert", headers={"X-Pin": str(i)})[0] for i in range(7)]
    assert codes[:5] == [401] * 5
    assert codes[5:] == [429, 429]
    # even the right PIN waits out the lockout
    assert w.post("revert", headers={"X-Pin": "4321"})[0] == 429


def test_settings_are_validated_with_plain_messages(web):
    w = web()
    status, body = w.post("settings", {"stream_matrix": 9})
    assert status == 400 and "stream matrix" in body["message"].lower()
    status, body = w.post("settings", {"level_limit_db": "abc"})
    assert status == 400 and "loudness limit" in body["message"].lower()
    status, body = w.post("settings", {"access_pin": "12"})
    assert status == 400 and "PIN" in body["message"]
    assert w.engine.settings.stream_matrix == 1  # nothing was half-applied


def test_settings_save_apply_and_are_private(web):
    w = web()
    status, body = w.post("settings", {"stream_matrix": 3, "spl_offset_db": "98.5",
                                       "x32_host": " ", "unknown_key": 1})
    assert status == 200 and body["ok"]
    assert w.engine.stream.base == "/mtx/03"
    assert w.engine.settings.spl_offset_db == 98.5
    saved = json.loads(w.config.read_text())
    assert saved["stream_matrix"] == 3 and "unknown_key" not in saved
    if os.name == "posix":
        assert stat.S_IMODE(w.config.stat().st_mode) == 0o600  # may hold the PIN
    # and it loads back
    assert settings_store.load(w.config).stream_matrix == 3


def test_auto_mode_is_never_remembered_between_sessions(web):
    w = web(mode="monitor")
    assert w.post("mode", {"mode": "suggest"})[1]["ok"]
    assert json.loads(w.config.read_text())["mode"] == "suggest"
    assert w.post("mode", {"mode": "auto"})[1]["ok"]
    assert w.engine.mode == "auto"
    assert json.loads(w.config.read_text())["mode"] == "suggest"  # still the saved one


def test_damaged_settings_file_falls_back_to_safe_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json")
    assert settings_store.load(path).mode == "monitor"
    path.write_text(json.dumps({"mode": "auto", "stream_matrix": 99, "eq_max_cut_db": -5, "junk": 1}))
    s = settings_store.load(path)
    assert (s.stream_matrix, s.eq_max_cut_db) == (1, 4.0)  # out-of-range values replaced
