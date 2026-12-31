"""The session log: one JSON line per thing that happened, for looking at later."""

import json
import logging
import re
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from app import main as app_main
from app.engine import Engine
from app.server import DashboardServer
from app.session_log import SessionLog, install_log_handler
from app.settings import Settings
from app.pco_settings import load_pco_settings
from audio.sources import MicSource, SyntheticSource
from planning_center.models import ServiceOrder, ServiceRow
from tests.test_engine import EQ_250, FAST, Rig, has_suggestion, wait_for

REPO = Path(__file__).resolve().parent.parent
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d.*[+-]\d\d:\d\d")


def lines(log_or_path):
    path = getattr(log_or_path, "path", log_or_path)
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def of_type(log, kind):
    return [line for line in lines(log) if line["type"] == kind]


class LoggedRig(Rig):
    """The engine tests' rig, with a session log and a dashboard to press buttons on."""

    def __init__(self, folder, scenario="muddy", **overrides):
        self.log = SessionLog(folder)
        super().__init__(scenario, session_log=self.log, **overrides)
        self.web = DashboardServer(self.engine, host="127.0.0.1", port=0,
                                   config_path=folder / "settings.json")
        self.web.httpd.server_close()

    def close(self):
        super().close()
        self.log.close()


def test_lines_have_version_time_and_type(tmp_path):
    log = SessionLog(tmp_path)
    path = log.path
    assert re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}\.jsonl", path.name)
    log.record("event", kind="info", text="one")
    log.record("event", kind="info", text="two")
    log.close()
    got = lines(path)
    for line in got:
        assert line["v"] == 1 and line["type"] and TIME.fullmatch(line["t"])
    assert got[-1]["type"] == "stop"
    assert got[-1]["counts"] == {"event": 2} and got[-1]["duration_s"] >= 0
    log.record("event", text="after closing")  # ignored
    log.close()
    assert len(lines(path)) == len(got)


def test_each_line_is_on_disk_at_once(tmp_path):
    log = SessionLog(tmp_path)
    log.record("event", kind="info", text="here already")
    assert lines(log)[0]["text"] == "here already"
    log.close()


def test_two_starts_in_one_second_get_their_own_files(tmp_path):
    first, second = SessionLog(tmp_path, clock=lambda: 1e9), SessionLog(tmp_path, clock=lambda: 1e9)
    assert first.path != second.path


def test_unwritable_folder_turns_logging_off(tmp_path):
    blocker = tmp_path / "sessions"
    blocker.write_text("this is a file, not a folder")
    log = SessionLog(blocker)
    log.record("event", text="must not raise")
    log.close()
    assert log.path is None
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, session_log=log)
    engine._event("still works")
    engine.tick()
    texts = [e["text"] for e in engine.snapshot()["events"]]
    assert texts[0] == "still works"
    assert sum("session log" in t for t in texts) == 1


def test_a_disk_that_fills_up_gives_one_warning(tmp_path):
    log = SessionLog(tmp_path)
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, session_log=log)

    class Full:
        def write(self, _):
            raise OSError(28, "No space left on device")

        def close(self):
            raise OSError(28, "No space left on device")

    log._file.close()
    log._file = Full()
    engine._event("one")
    engine._event("two")
    assert log.path is None
    engine.tick()
    engine.tick()
    assert sum("session log" in e["text"] for e in engine.snapshot()["events"]) == 1


def both_finish(*targets):
    threads = [threading.Thread(target=t, daemon=True) for t in targets]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    return not any(thread.is_alive() for thread in threads)


def test_a_full_disk_cannot_deadlock_a_thread_that_holds_the_engine_lock(tmp_path):
    log = SessionLog(tmp_path)
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, session_log=log)
    held, writing = threading.Event(), threading.Event()

    class Full:
        def write(self, _):
            writing.set()
            time.sleep(0.2)
            raise OSError(28, "No space left on device")

        def close(self):
            pass

    log._file.close()
    log._file = Full()

    def holds_the_engine_lock():  # like the tick, warning while it works
        with engine._lock:
            held.set()
            writing.wait(5)
            logging.getLogger("app.engine").warning("under the engine lock")

    def logs_a_warning():  # this one's line is the write that fails
        held.wait(5)
        logging.getLogger("app.server").warning("from a web request")

    handler = install_log_handler(log)
    try:
        assert both_finish(holds_the_engine_lock, logs_a_warning), "deadlocked"
    finally:
        logging.getLogger().removeHandler(handler)
    engine.tick()
    assert sum("session log" in e["text"] for e in engine.snapshot()["events"]) == 1


def test_two_threads_hitting_a_full_disk_give_one_warning(tmp_path, caplog):
    log = SessionLog(tmp_path)
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, session_log=log)
    writing = threading.Event()

    class Full:
        def write(self, _):
            writing.set()
            time.sleep(0.2)
            raise OSError(28, "No space left on device")

        def close(self):
            pass

    class LetOthersIn:
        """A lock that gives waiting threads their turn as soon as it is released."""

        def __init__(self):
            self.lock = threading.RLock()

        def __enter__(self):
            self.lock.acquire()

        def __exit__(self, *_):
            self.lock.release()
            time.sleep(0.05)

    log._file.close()
    log._file = Full()
    log._lock = LetOthersIn()

    def second():
        writing.wait(5)
        log.record("event", text="second")

    assert both_finish(lambda: log.record("event", text="first"), second)
    engine.tick()
    engine.tick()
    assert sum("could not write the session log" in r.message for r in caplog.records) == 1
    assert sum("session log" in e["text"] for e in engine.snapshot()["events"]) == 1


def test_watch_mode_records_suggestions_it_does_not_show(tmp_path):
    rig = LoggedRig(tmp_path, "muddy", mode="monitor")
    try:
        def shown():
            return [s for s in of_type(rig.log, "suggestion")
                    if s["id"] == "eq:250:cut" and s["event"] == "shown"]

        assert wait_for(shown)
        assert shown()[0]["mode"] == "monitor"
        assert rig.engine.snapshot()["suggestions"] == []
    finally:
        rig.close()


def test_start_fresh_is_named_as_the_spec_names_it(tmp_path):
    log = SessionLog(tmp_path)
    log.record_action("channel_fresh", {"n": 3})
    (action,) = of_type(log, "action")
    assert action["what"] == "start_fresh" and action["details"] == {"n": 3}


def test_the_start_line_names_the_microphone(tmp_path):
    class Mic:
        def device_name(self):
            return "UMIK-1 Mono"

    for folder, source, wanted in (("a", Mic(), "UMIK-1 Mono"),
                                   ("b", SyntheticSource("balanced"), 7)):
        log, handler = app_main.open_session_log(
            tmp_path / folder, Settings(mic_device=7), simulated=False, source=source)
        log.close()
        logging.getLogger().removeHandler(handler)
        settings = lines(next((tmp_path / folder).glob("*.jsonl")))[0]["settings"]
        assert settings["microphone"] == wanted and settings["calibrated"] is False


def test_the_microphone_reports_the_name_of_the_device_it_uses(monkeypatch):
    asked = []

    def query_devices(device, kind):
        asked.append((device, kind))
        return {"name": "UMIK-1 Mono"}

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(query_devices=query_devices))
    assert MicSource().device_name() == "UMIK-1 Mono"
    assert asked == [(None, "input")]
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # no audio library
    assert MicSource().device_name() is None


def test_a_disabled_log_does_nothing():
    log = SessionLog.disabled()
    log.record("event", text="x")
    log.close()
    assert log.path is None


def test_values_json_cannot_hold_do_not_break_the_file(tmp_path):
    log = SessionLog(tmp_path)
    log.record("sound", level_db=float("-inf"), odd=object(), bands=[float("nan")])
    got = lines(log)[0]
    assert got["level_db"] is None and got["bands"] == [None]


def test_warnings_from_the_app_become_error_lines(tmp_path):
    log = SessionLog(tmp_path)
    handler = install_log_handler(log)
    try:
        logging.getLogger("app.engine").info("not this")
        logging.getLogger("somebody.else").warning("nor this")
        try:
            raise OSError("could not reach 192.168.1.50")
        except OSError:
            logging.getLogger("app.engine").exception("tick %s", "failed")
    finally:
        logging.getLogger().removeHandler(handler)
    (got,) = of_type(log, "error")
    assert got["where"] == "app.engine"
    assert got["message"].startswith("tick failed") and "OSError" in got["message"]
    assert "192.168" not in got["message"]


def test_engine_session_records_sound_suggestions_and_changes(tmp_path):
    rig = LoggedRig(tmp_path, "muddy", mode="suggest")
    try:
        assert wait_for(lambda: has_suggestion(rig))
        assert rig.web.perform("apply", {"id": "eq:250:cut"}) == (True, "")
        assert wait_for(lambda: rig.gain_db() < -0.5)
        rig.web.perform("dismiss", {"id": "eq:250:cut"})
        assert wait_for(lambda: any(s["event"] == "gone" for s in of_type(rig.log, "suggestion")))
        time.sleep(5.5)
    finally:
        rig.close()
    path = next(tmp_path.glob("*.jsonl"))
    sounds = of_type(path, "sound")
    assert len(sounds) >= 2
    full = sounds[-1]
    assert len(full["bands"]) == 8
    assert set(full["bands"][0]) == {"hz", "level_db", "dev_db", "state"}
    assert {"signal", "level_db", "calibrated", "settled", "mode", "hands_off", "console_online"} <= set(full)
    for mix in (full["main"], full["stream"]):
        assert {"fader_db", "muted", "eq"} <= set(mix)
        assert set(mix["eq"][0]) == {"band", "hz", "gain_db"}
    gaps = [time.mktime(time.strptime(b["t"][:19], "%Y-%m-%dT%H:%M:%S"))
            - time.mktime(time.strptime(a["t"][:19], "%Y-%m-%dT%H:%M:%S")) for a, b in zip(sounds, sounds[1:])]
    assert all(g >= 4 for g in gaps), gaps

    shown = [s for s in of_type(path, "suggestion") if s["id"] == "eq:250:cut" and s["event"] == "shown"]
    assert shown
    assert {"title", "kind", "target", "centre_hz", "delta_db", "can_apply", "auto", "note"} <= set(shown[0])
    assert shown[0]["centre_hz"] == 250 and shown[0]["delta_db"] < 0
    change = next(c for c in of_type(path, "change") if c["origin"] == "approved")
    assert change["address"] == EQ_250 and change["after"] < change["before"]
    assert change["label"] and change["reason"]
    assert any(a["what"] == "approve" and a["details"] == {"id": "eq:250:cut"} for a in of_type(path, "action"))
    assert any(e["kind"] == "approved" for e in of_type(path, "event"))


def test_mixer_page_changes_hand_changes_refusals_and_undo(tmp_path):
    rig = LoggedRig(tmp_path, "balanced", mode="suggest")
    try:
        assert wait_for(lambda: rig.engine._raw("/ch/01/mix/fader") is not None, 10)
        assert wait_for(lambda: rig.engine._raw("/main/st/mix/fader") is not None, 10)
        assert rig.web.perform("channel", {"n": 1, "param": "fader", "value": -12})[0]
        (change,) = of_type(rig.log, "change")
        assert change["origin"] == "mixer" and change["address"] == "/ch/01/mix/fader"
        assert change["after"] == -12 and change["before"] is not None and change["label"] == "Ch 1 fader"

        rig.sim.set_local("/main/st/mix/fader", 0.5)  # someone moves the board
        assert wait_for(lambda: of_type(rig.log, "hand_change"), 10)
        hand = of_type(rig.log, "hand_change")[0]
        assert hand["address"] == "/main/st/mix/fader" and hand["value"] == -10 and hand["label"]

        rig.engine.channels.client.set = lambda *a, **k: None  # the board ignores us
        assert rig.web.perform("channel", {"n": 1, "param": "fader", "value": -20})[0]
        assert wait_for(lambda: of_type(rig.log, "refused"), 10)
        refused = of_type(rig.log, "refused")[0]
        assert refused["address"] == "/ch/01/mix/fader"
        assert refused["asked"] == "\u221220.0 dB" and refused["board"] == "\u221212.0 dB"
    finally:
        rig.close()


def test_undo_is_recorded_as_changes(tmp_path):
    rig = LoggedRig(tmp_path, "balanced", mode="suggest")
    try:
        assert wait_for(lambda: rig.engine._raw("/main/st/mix/fader") is not None, 10)
        assert rig.engine.nudge("main", -2)[0]
        assert rig.engine.revert_all()[0]
    finally:
        rig.close()
    path = next(tmp_path.glob("*.jsonl"))
    first, second = of_type(path, "change")
    assert first["origin"] == second["origin"] == "manual"
    assert (second["before"], second["after"]) == (first["after"], first["before"])


def test_the_current_service_item_is_recorded_when_it_changes(tmp_path):
    log = SessionLog(tmp_path)
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True, session_log=log)
    engine.tick()
    rows = (ServiceRow("1", None, "Opener", "song", "G"), ServiceRow("2", None, "Message", "item"))
    engine.service.set_order(ServiceOrder("p", "Sunday", None, (), rows))
    engine.tick()
    engine.tick()
    engine.service.move(1)
    engine.tick()
    got = [{k: s[k] for k in ("title", "kind", "key", "position")} for s in of_type(log, "service")]
    assert got == [{"title": "Opener", "kind": "song", "key": "G", "position": 1},
                   {"title": "Message", "kind": "item", "key": None, "position": 2}]


def test_channel_visits_and_findings_are_recorded(tmp_path):
    log = SessionLog(tmp_path)
    engine = Engine(Settings(mode="suggest"), SyntheticSource("balanced"), simulated=True,
                    session_log=log, channels_file=tmp_path / "channels.json")
    helper = engine.channel_help
    helper.channels.update({n: ("Vocal" if n == 1 else "") for n in range(1, 33)}, set(), set())
    assert helper.channels.confirm({1: next(i for i in helper.instruments if i != "leave_alone")})[0]
    inst = helper.instruments[helper.channels.helped_kind(1)]
    from audio.bands import BAND_CENTERS

    reading = [inst.target_db.get(c, 0.0) - 20.0 for c in BAND_CENTERS]
    loud = next(i for i, c in enumerate(BAND_CENTERS) if inst.judge_from_hz < c <= inst.judge_to_hz)
    reading[loud] += 15.0
    helper.listener.tick = lambda now, visits: (1, reading)
    helper._muted = lambda n: False  # there is no console to say so
    for _ in range(helper.judge.visits_needed):
        helper.tick(100.0)
    helper.findings(100.0)
    helper.findings(100.2)
    visit = of_type(log, "channel_visit")[0]
    assert visit["n"] == 1 and visit["kind"] == helper.channels.helped_kind(1)
    assert len(visit["bands"]) == 8 and visit["quiet"] is False
    (finding,) = of_type(log, "channel_finding")
    assert finding["n"] == 1 and finding["centre_hz"] == BAND_CENTERS[loud]
    assert finding["delta_db"] < 0 and finding["word"]


def test_no_secrets_in_the_log(tmp_path, monkeypatch):
    monkeypatch.setenv("PCO_APP_ID", "app-id-zzqq")
    monkeypatch.setenv("PCO_SECRET", "s3cr3t-pco-value")
    settings = Settings(access_pin="4321", x32_host="192.168.1.50")
    log, handler = app_main.open_session_log(tmp_path, settings, simulated=True,
                                             source=SyntheticSource("balanced"))
    try:
        engine = Engine(settings, SyntheticSource("balanced"), simulated=True,
                        session_log=log, pco=load_pco_settings())
        web = DashboardServer(engine, host="127.0.0.1", port=0, config_path=tmp_path / "s.json")
        web.httpd.server_close()
        engine._connect_console = lambda: None
        web.perform("settings", {"access_pin": "4321", "tolerance_db": 6, "x32_host": "192.168.1.50",
                                 "pin": "4321"})
        web.perform("mode", {"mode": "suggest", "access_pin": "4321"})
        web.perform("nonsense 4321", {"id": "4321"})
        engine._event("Connected to the X32 at 192.168.1.50.")
        engine.tick()
    finally:
        log.close()
        logging.getLogger().removeHandler(handler)
    text = next(tmp_path.glob("*.jsonl")).read_text()
    for secret in ("4321", "s3cr3t-pco-value", "app-id-zzqq", "192.168.1.50"):
        assert secret not in text
    start = json.loads(text.splitlines()[0])
    assert start["type"] == "start" and start["simulated"] is True
    assert start["settings"]["tolerance_db"] == Settings().tolerance_db and "app" in start
    actions = [json.loads(l) for l in text.splitlines() if '"type": "action"' in l]
    assert actions[0]["details"] == {"tolerance_db": 6}


def test_practice_mode_log_stays_out_of_the_repo(tmp_path, monkeypatch):
    sessions = REPO / "logs" / "sessions"
    before = set(sessions.glob("*"))
    paths = []

    class Seen(Engine):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            paths.append(self.session_log.path)

    def stop(_seconds):
        raise KeyboardInterrupt

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr("app.engine.Engine", Seen)
    monkeypatch.setattr(app_main, "time", SimpleNamespace(sleep=stop))
    handlers = list(logging.getLogger().handlers)
    assert app_main.main(["--simulate", "--host", "127.0.0.1", "--port", str(port)]) == 0
    assert set(sessions.glob("*")) == before
    (path,) = paths
    assert REPO not in path.parents
    got = lines(path)
    assert got[0]["type"] == "start" and got[-1]["type"] == "stop"
    assert [h for h in logging.getLogger().handlers if h not in handlers
            and type(h).__module__ == "app.session_log"] == []


def test_bus_and_solo_changes_are_recorded(tmp_path):
    rig = LoggedRig(tmp_path, "balanced", mode="suggest")
    addresses = ("/bus/02/mix/fader", "/bus/02/eq/3/g", "/bus/02/mix/on",
                 "/-stat/solosw/05", "/-stat/solosw/50")
    try:
        bank = rig.engine.channels
        bank.refresh_overview(force=True)
        bank.ensure_bus_detail(2)
        assert wait_for(lambda: all(rig.engine._raw(a) is not None for a in addresses), 15)
        for action, body in (("bus", {"n": 2, "param": "fader", "value": -6}),
                             ("bus", {"n": 2, "param": "eq3_g", "value": -3}),
                             ("bus", {"n": 2, "param": "mute", "value": True}),
                             ("channel", {"n": 5, "param": "solo", "value": True}),
                             ("bus", {"n": 2, "param": "solo", "value": True})):
            assert rig.web.perform(action, body) == (True, ""), body
        changes = of_type(rig.log, "change")
        assert [(c["address"], c["label"], c["after"]) for c in changes] == [
            ("/bus/02/mix/fader", "Bus 2 fader", -6.0),
            ("/bus/02/eq/3/g", "Bus 2 EQ band 3 gain", -3.0),
            ("/bus/02/mix/on", "Bus 2 mute", "muted"),
            ("/-stat/solosw/05", "Ch 5 solo", "on"),
            ("/-stat/solosw/50", "Bus 2 solo", "on")]
        assert [c["before"] for c in changes] == [0.0, 0.0, "not muted", "off", "off"]
        assert all(c["origin"] == "mixer" and c["reason"] == "Mixer page" for c in changes)
        actions = [a for a in of_type(rig.log, "action") if a["what"] == "bus"]
        assert len(actions) == 4 and actions[0]["details"] == {"n": 2, "param": "fader", "value": -6}
    finally:
        rig.close()
