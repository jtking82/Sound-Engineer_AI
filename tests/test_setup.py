"""Setup options, the saved change log, the Main-muted guard, and an independent check of the scales."""

import json
import socket
import time
from types import SimpleNamespace

import pytest

from app import main as app_main
from app import settings as settings_store
from mixer import x32_values as scales
from tests.test_engine import EQ_250, Rig, wait_for
from audio.sources import SyntheticSource
from app.engine import Engine
from app.settings import Settings


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("CSAI_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr("audio.sources.list_input_devices", lambda: [
        {"index": 3, "name": "HDA Intel PCH", "channels": 2, "sample_rate": 48000},
        {"index": 7, "name": "UMIK-1 Mono", "channels": 1, "sample_rate": 48000}])
    return tmp_path


def test_setup_options_are_saved_and_the_app_exits(config):
    code = app_main.main(["--save-settings", "--x32", "192.168.1.50", "--pin", "2468",
                          "--mic", "umik", "--stream-matrix", "3"])
    assert code == 0
    saved = settings_store.load()
    assert (saved.x32_host, saved.access_pin, saved.mic_device, saved.stream_matrix) == ("192.168.1.50", "2468", 7, 3)
    assert oct((config / "settings.json").stat().st_mode & 0o777) == oct(0o600)


def test_setup_keeps_what_was_not_mentioned(config):
    app_main.main(["--save-settings", "--x32", "10.0.0.5", "--pin", "9999"])
    app_main.main(["--save-settings", "--stream-matrix", "2"])
    saved = settings_store.load()
    assert (saved.x32_host, saved.access_pin, saved.stream_matrix) == ("10.0.0.5", "9999", 2)


@pytest.mark.parametrize("args", [["--pin", "12"], ["--stream-matrix", "9"], ["--mic", "nonexistent"], ["--mic", "99"]])
def test_bad_setup_answers_are_refused_and_nothing_is_saved(config, args, capsys):
    assert app_main.main(["--save-settings", "--x32", "10.0.0.5", *args]) == 1
    assert "Could not save" in capsys.readouterr().err
    assert settings_store.load().x32_host == ""


def test_save_settings_alone_is_an_error(config):
    with pytest.raises(SystemExit):
        app_main.main(["--save-settings"])


def test_what_happens_is_kept_in_a_log_file(tmp_path):
    log = tmp_path / "logs" / "changes.jsonl"
    rig = Rig.__new__(Rig)  # a rig whose engine writes a change log
    from mixer.x32_simulator import X32Simulator
    sim = X32Simulator().start()
    engine = Engine(Settings(x32_host=sim.host), SyntheticSource("balanced"), x32_port=sim.port,
                    simulated=True, change_log=log)
    engine.start()
    try:
        assert wait_for(lambda: engine.snapshot()["console"]["online"], 10)
        assert wait_for(lambda: engine._polled_once, 10)
        engine.set_hands_off(True)
        assert wait_for(lambda: log.exists() and "Hands off" in log.read_text())
        entry = json.loads(log.read_text().splitlines()[-1])
        assert set(entry) == {"time", "kind", "text"} and entry["time"].startswith("20")
    finally:
        engine.stop()
        sim.stop()


def test_a_log_that_cannot_be_written_never_breaks_the_app(tmp_path):
    blocker = tmp_path / "logs"
    blocker.write_text("this is a file, not a folder")
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, change_log=blocker / "changes.jsonl")
    engine._event("still works")  # must not raise
    assert engine.snapshot()["events"][0]["text"] == "still works"


def test_auto_does_nothing_while_main_is_muted():
    rig = Rig("muddy", mode="suggest")
    try:
        rig.sim.set_local("/main/st/mix/on", 0)
        assert wait_for(lambda: rig.engine._raw("/main/st/mix/on") == 0, 10)
        assert rig.engine.set_mode("auto")[0]
        before = rig.gain_db()
        time.sleep(8)
        assert rig.gain_db() == before and rig.writes() == []
    finally:
        rig.close()


# The same checks a second, independently written version of this project used for the console's value scales.

@pytest.mark.parametrize("value,db", [(1.0, 10.0), (0.75, 0.0), (0.5, -10.0), (0.25, -30.0), (0.0625, -60.0), (0.0, -90.0)])
def test_fader_curve_known_points(value, db):
    assert scales.fader_to_db(value) == pytest.approx(db)


@pytest.mark.parametrize("db", [-80, -45, -20.5, -10, -3, 0, 4.5, 10])
def test_fader_round_trip(db):
    assert scales.fader_to_db(scales.db_to_fader(db)) == pytest.approx(db, abs=0.2)


def test_eq_gain_scale():
    assert scales.eq_gain_to_db(0.5) == 0.0
    assert scales.db_to_eq_gain(-15) == 0.0 and scales.db_to_eq_gain(15) == 1.0


@pytest.mark.parametrize("hz", [20, 100, 250, 1000, 3150, 20000])
def test_eq_frequency_round_trip(hz):
    assert scales.eq_freq_to_hz(scales.hz_to_eq_freq(hz)) == pytest.approx(hz, rel=0.02)


def test_practice_mode_never_touches_the_real_channel_list(tmp_path, monkeypatch):
    real = tmp_path / "real"
    monkeypatch.setenv("CSAI_CONFIG_DIR", str(real))
    engines, confirmed = [], []

    class Seen(Engine):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            engines.append(self)

    def confirm_then_stop(_seconds):
        engine = engines[0]
        assert wait_for(lambda: len(engine.snapshot()["channel_help"]["channels"]) >= 31, 20)
        rows = engine.snapshot()["channel_help"]["channels"]
        confirmed.append(engine.confirm_channels({r["n"]: "leave_alone" for r in rows},
                                                 {r["n"]: r["name"] for r in rows}))
        raise KeyboardInterrupt

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr("app.engine.Engine", Seen)
    monkeypatch.setattr(app_main, "time", SimpleNamespace(sleep=confirm_then_stop))
    assert app_main.main(["--simulate", "--host", "127.0.0.1", "--port", str(port)]) == 0
    assert confirmed == [(True, "")]
    assert not (real / "channels.json").exists()
