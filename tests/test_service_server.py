"""The order of service on the Dashboard: endpoints, practice-mode plan and the not-set-up message."""

import pytest

from app.engine import Engine
from app.pco_settings import PcoSettings, load_pco_settings
from app.service_state import NOT_SET_UP_TEXT
from app.settings import Settings
from audio.sources import SyntheticSource
from tests.test_mixer_server import Web, wait_for


@pytest.fixture
def web(tmp_path):
    w = Web(tmp_path)
    yield w
    w.server.stop()
    w.engine.stop()
    w.sim.stop()


def test_practice_mode_shows_a_made_up_plan(web):
    data = web.get("/api/service")
    assert data["rows"] and data["mode"] == "manual"
    assert data["current_index"] == 0
    assert "LIVE" not in data["status"]["text"]


def test_next_and_previous_move_one_row_and_stop_at_the_ends(web):
    status, body = web.post("service_step", {"step": 1})
    assert status == 200 and body["ok"]
    assert web.get("/api/service")["current_index"] == 1
    web.post("service_step", {"step": -1})
    web.post("service_step", {"step": -1})
    assert web.get("/api/service")["current_index"] == 0


def test_bad_step_values_are_refused(web):
    for bad in (0, 2, "next", True, None):
        status, body = web.post("service_step", {"step": bad})
        assert not body["ok"], bad
    assert web.get("/api/service")["current_index"] == 0


def test_stepping_needs_no_pin_but_other_changes_still_do(tmp_path):
    w = Web(tmp_path, access_pin="4321")
    try:
        status, body = w.post("service_step", {"step": 1})
        assert body["ok"]
        status, _ = w.post("mode", {"mode": "auto"})
        assert status == 401
    finally:
        w.server.stop(); w.engine.stop(); w.sim.stop()


def test_real_run_without_credentials_says_so_and_does_not_crash():
    engine = Engine(Settings(), SyntheticSource("balanced"), pco=PcoSettings())
    engine._start_service_order()
    assert wait_for(lambda: engine.service.snapshot()["status"]["text"] == NOT_SET_UP_TEXT, timeout=5)
    assert engine.service.snapshot()["rows"] == []
    engine._stop.set()


def test_placeholder_credentials_count_as_not_set_up(tmp_path):
    env = tmp_path / ".env"
    env.write_text("PCO_APP_ID=your-app-id-here\nPCO_SECRET=your-secret-here\n")
    s = load_pco_settings(env_file=env)
    assert not s.configured and s.service_type == "Weekend Experience"


def test_env_file_is_read_and_real_variables_win(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('PCO_APP_ID=abc\nPCO_SECRET="xyz"\nPCO_SERVICE_TYPE=Sunday\n')
    s = load_pco_settings(env_file=env)
    assert s.configured and s.service_type == "Sunday" and s.secret == "xyz"
    monkeypatch.setenv("PCO_SERVICE_TYPE", "Other")
    assert load_pco_settings(env_file=env).service_type == "Other"


def test_credentials_never_appear_in_repr():
    assert "secret-value" not in repr(PcoSettings(app_id="id-value", secret="secret-value"))
