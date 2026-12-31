"""The Mixer's web endpoints, with a simulated console behind them."""

import json
import time
import urllib.error
import urllib.request

import pytest

from app.engine import Engine
from app.server import DashboardServer
from app.settings import Settings
from audio.sources import SyntheticSource
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import fader_to_db


def wait_for(condition, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


class Web:
    def __init__(self, tmp_path, **settings):
        self.engine = self.server = None
        self.sim = X32Simulator().start()
        try:  # a rig that fails to start must not leave its threads running
            self.engine = Engine(Settings(x32_host=self.sim.host, **settings), SyntheticSource("balanced"),
                                 x32_port=self.sim.port, simulated=True)
            self.engine.start()
            self.server = DashboardServer(self.engine, host="127.0.0.1", port=0,
                                          config_path=tmp_path / "s.json")
            self.server.start()
            self.base = f"http://127.0.0.1:{self.server.port}"
            assert wait_for(lambda: self.engine.channels.overview()[8]["name"] == "Kick")
        except BaseException:
            self.close()
            raise

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return json.loads(r.read())

    def post(self, action, body, pin=None):
        req = urllib.request.Request(self.base + "/api/" + action, data=json.dumps(body).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        if pin:
            req.add_header("X-Pin", pin)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def close(self):
        if self.server is not None:
            self.server.stop()
        if self.engine is not None:
            self.engine.stop()
        self.sim.stop()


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


def test_channels_and_live_endpoints(web):
    w = web()
    data = w.get("/api/channels?n=5")
    assert data["online"] and len(data["channels"]) == 32 and data["channels"][4]["name"] == "Acoustic"
    assert wait_for(lambda: w.get("/api/channels?n=5")["detail"]["preamp"]["gain_db"] == 20.0)
    assert w.get("/api/channels")["detail"] is None
    assert w.get("/api/channels?n=99")["detail"] is None  # out of range is ignored, not an error
    assert w.get("/api/channels?n=abc")["detail"] is None
    assert wait_for(lambda: w.get("/api/live")["rta"] is not None)
    assert len(w.get("/api/live")["inputs"]) == 32


def test_the_page_serves_the_mixer_files(web):
    w = web()
    for path, kind in (("/static/mixer.js", "javascript"), ("/static/mixer.css", "text/css")):
        with urllib.request.urlopen(w.base + path) as r:
            assert r.status == 200 and kind in r.headers["Content-Type"]
    with urllib.request.urlopen(w.base + "/") as r:
        html = r.read().decode()
    assert "view-mixer" in html and "mixer.js" in html


def test_fader_mute_and_mix_actions(web):
    w = web()
    assert w.post("channel", {"n": 9, "param": "fader", "value": -8})[1]["ok"]
    assert wait_for(lambda: fader_to_db(w.sim.state["/ch/09/mix/fader"]) == pytest.approx(-8, abs=0.1))
    assert w.post("channel", {"n": 9, "param": "mute", "value": True})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/ch/09/mix/on"] == 0)
    status, result = w.post("mix", {"key": "main", "param": "fader", "value": -2})
    assert result["ok"]
    assert wait_for(lambda: fader_to_db(w.sim.state["/main/st/mix/fader"]) == pytest.approx(-2, abs=0.1))
    assert not w.post("mix", {"key": "bogus", "param": "fader", "value": 0})[1]["ok"]
    assert not w.post("channel", {"n": 40, "param": "fader", "value": 0})[1]["ok"]
    assert not w.post("channel", {"n": 1, "param": "eq1_g", "value": 99})[1]["ok"]


def test_gain_endpoint_needs_unlock_and_rejects_junk(web):
    w = web()
    assert "locked" in w.post("gain", {"n": 5, "delta_db": 1})[1]["message"].lower()
    assert w.post("gain_unlock", {"on": True})[1]["ok"]
    assert w.post("gain", {"n": 5, "delta_db": 1})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/headamp/004/gain"] > 0.444)
    for bad in ({"n": "5", "delta_db": 1}, {"n": True, "delta_db": 1}, {"n": 5, "delta_db": "1"},
                {"n": 5, "delta_db": None}, {"n": 5}):
        assert not w.post("gain", bad)[1]["ok"]
    assert w.post("gain_unlock", {"on": False})[1]["ok"]
    assert not w.post("gain", {"n": 5, "delta_db": 1})[1]["ok"]


def test_spectrum_source_endpoints(web):
    w = web()
    assert w.post("rta_source", {"source": "ch:5"})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/-prefs/rta/source"] == 6)
    assert not w.post("rta_source", {"source": "ch:99"})[1]["ok"]
    assert w.post("rta_pos", {"post": False})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/-prefs/rta/pos"] == 0)


def test_with_a_pin_changes_need_it_but_locking_gain_again_does_not(web):
    w = web(access_pin="1234")
    status, result = w.post("channel", {"n": 1, "param": "fader", "value": -3})
    assert status == 401 and result["pin_required"]
    assert w.post("channel", {"n": 1, "param": "fader", "value": -3}, pin="1234")[1]["ok"]
    assert w.post("gain_unlock", {"on": True})[0] == 401
    assert w.post("gain_unlock", {"on": True}, pin="1234")[1]["ok"]
    status, result = w.post("gain_unlock", {"on": False})  # always allowed
    assert status == 200 and result["ok"]
    assert w.post("gain", {"n": 5, "delta_db": 1})[0] == 401
    assert w.post("rta_source", {"source": "main"})[0] == 401
    # reading is open, like the rest of the dashboard
    assert w.get("/api/channels")["online"]


def test_hands_off_blocks_the_mixer_but_not_reading(web):
    w = web()
    assert w.post("hands_off", {"on": True})[1]["ok"]
    result = w.post("channel", {"n": 1, "param": "fader", "value": -3})[1]
    assert not result["ok"] and "hands off" in result["message"].lower()
    assert w.get("/api/channels")["hands_off"] is True


def test_bus_action_and_bus_detail(web):
    w = web()
    assert w.post("bus", {"n": 2, "param": "fader", "value": -8})[1]["ok"]
    assert wait_for(lambda: fader_to_db(w.sim.state["/bus/02/mix/fader"]) == pytest.approx(-8, abs=0.1))
    assert w.post("bus", {"n": 2, "param": "solo", "value": True})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/-stat/solosw/50"] == 1)
    assert w.post("channel", {"n": 5, "param": "solo", "value": True})[1]["ok"]
    assert wait_for(lambda: w.sim.state["/-stat/solosw/05"] == 1)
    for bad in ({"n": 17, "param": "fader", "value": 0}, {"n": "2", "param": "fader", "value": 0},
                {"n": 2, "param": "pan", "value": 0}, {"param": "fader", "value": 0}):
        assert not w.post("bus", bad)[1]["ok"]
    data = w.get("/api/channels?bus=2")
    assert len(data["buses"]) == 16 and data["bus_detail"]["n"] == 2 and data["detail"] is None
    assert wait_for(lambda: len(w.get("/api/channels?bus=2")["bus_detail"]["members"]) == 7)
    data = w.get("/api/channels?n=3&bus=3")
    assert data["detail"]["n"] == 3 and data["bus_detail"]["n"] == 3
    for query in ("", "?bus=0", "?bus=17", "?bus=abc"):
        assert w.get("/api/channels" + query)["bus_detail"] is None


def test_bus_action_needs_pin(web):
    w = web(access_pin="1234")
    for action, body in (("bus", {"n": 2, "param": "fader", "value": -3}),
                         ("bus", {"n": 2, "param": "solo", "value": True}),
                         ("channel", {"n": 1, "param": "solo", "value": True})):
        status, result = w.post(action, body)
        assert status == 401 and result["pin_required"]
    assert w.sim.received == []
    assert w.post("bus", {"n": 2, "param": "solo", "value": True}, pin="1234")[1]["ok"]
