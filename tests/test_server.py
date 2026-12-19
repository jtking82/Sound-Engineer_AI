import json
import urllib.error
import urllib.request

import pytest

from ai.advisor import Settings
from ai.engine import AssistantEngine
from app.server import Dashboard
from audio.synthetic import FakeRoom


def call(dash, path, body=None, pin=None):
    url = f"http://127.0.0.1:{dash.port}{path}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET")
    request.add_header("Content-Type", "application/json")
    if pin:
        request.add_header("X-PIN", pin)
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


@pytest.fixture
def make_dashboard(client):
    made = []

    def make(**kwargs):
        engine = AssistantEngine(client, Settings())
        engine.refresh_mixer()
        dash = Dashboard(engine, host="127.0.0.1", port=0, **kwargs).start()
        made.append(dash)
        return dash
    yield make
    for dash in made:
        dash.close()


def test_serves_the_page_and_state(make_dashboard):
    dash = make_dashboard()
    status, body = call(dash, "/")
    assert status == 200 and b"Hands off" in body
    status, body = call(dash, "/api/state")
    state = json.loads(body)
    assert state["mode"] == "monitor"
    assert state["mix"]["main"]["fader_db"] == 0.0
    assert "simulation" not in state


def test_mode_and_hands_off(make_dashboard):
    dash = make_dashboard()
    assert call(dash, "/api/mode", {"mode": "auto"})[0] == 200
    assert dash.engine.mode.value == "auto"
    assert call(dash, "/api/hands-off", {})[0] == 200
    assert dash.engine.mode.value == "monitor"
    assert call(dash, "/api/mode", {"mode": "turbo"})[0] == 409


def test_errors_come_back_as_messages(make_dashboard):
    dash = make_dashboard()
    status, body = call(dash, "/api/level-target", {"action": "set"})
    assert status == 409
    assert "listening" in json.loads(body)["error"].lower()
    assert call(dash, "/api/suggestions/abc123/approve", {})[0] == 409
    assert call(dash, "/api/nothing", {})[0] == 404


def test_cannot_read_files_outside_the_page_folder(make_dashboard):
    dash = make_dashboard()
    for path in ("/../server.py", "/%2e%2e/server.py", "/../../ai/engine.py", "/nope.html"):
        assert call(dash, path)[0] == 404


def test_pin_protects_changes_but_not_viewing(make_dashboard):
    dash = make_dashboard(pin="2468")
    assert call(dash, "/api/state")[0] == 200
    assert json.loads(call(dash, "/api/state")[1])["pin_required"] is True
    assert call(dash, "/api/mode", {"mode": "auto"})[0] == 403
    assert call(dash, "/api/mode", {"mode": "auto"}, pin="1111")[0] == 403
    assert dash.engine.mode.value == "monitor"
    assert call(dash, "/api/mode", {"mode": "auto"}, pin="2468")[0] == 200


def test_simulation_room_switch(make_dashboard):
    room = FakeRoom("balanced", pace=False)
    dash = make_dashboard(room=room)
    state = json.loads(call(dash, "/api/state")[1])
    assert state["simulation"]["profile"] == "balanced"
    assert call(dash, "/api/room", {"profile": "boomy"})[0] == 200
    assert room.profile == "boomy"
    assert call(dash, "/api/room", {"profile": "spooky"})[0] == 409


def test_bad_json_is_rejected(make_dashboard):
    dash = make_dashboard()
    request = urllib.request.Request(f"http://127.0.0.1:{dash.port}/api/mode", data=b"{not json",
                                     method="POST")
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=3)
    assert error.value.code == 400
