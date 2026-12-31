"""End-to-end tests: real engine, simulated X32, simulated room."""

import time

import pytest

from app.engine import Engine
from app.settings import Settings
from app.simulation import SimulatedRoom
from audio.sources import SyntheticSource
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import db_to_eq_gain, eq_gain_to_db

EQ_250 = "/main/st/eq/2/g"  # the simulator's default band 2 sits at 250 Hz
EQ_500 = "/main/st/eq/3/g"  # band 3 sits at 500 Hz
FAST = dict(slow_s=1.0)


def wait_for(condition, timeout=20.0, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(step)
    return False


class Rig:
    def __init__(self, scenario="muddy", session_log=None, **overrides):
        self.engine = self.room = None
        self.sim = X32Simulator().start()
        try:  # a rig that fails to start must not leave its threads running
            self.source = SyntheticSource(scenario)
            self.room = SimulatedRoom(self.sim, self.source).start()
            settings = dict(
                x32_host=self.sim.host, persist_seconds=1.5, min_interval_s=1.0,
                mode="monitor",
            )
            settings.update(overrides)
            self.engine = Engine(
                Settings(**settings), self.source, x32_port=self.sim.port,
                simulated=True, advisor_overrides=FAST, session_log=session_log,
            )
            self.engine.start()
            if self.engine.client is not None:  # (tests may deliberately configure no console)
                assert wait_for(lambda: self.engine.snapshot()["console"]["online"], 10)
                assert wait_for(lambda: self.engine._polled_once, 10)
        except BaseException:
            self.close()
            raise

    def gain_db(self, address=EQ_250):
        return eq_gain_to_db(self.sim.state[address])

    def writes(self):
        return [w for w in self.sim.received if w[0].endswith("/g") or w[0].endswith("/fader")]

    def close(self):
        if self.engine is not None:
            self.engine.stop()
        if self.room is not None:
            self.room.stop()
        self.sim.stop()


@pytest.fixture
def make_rig():
    rigs = []

    def factory(*args, **kwargs):
        rig = Rig(*args, **kwargs)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.close()


def has_suggestion(rig, suggestion_id="eq:250:cut"):
    return any(s["id"] == suggestion_id for s in rig.engine.snapshot()["suggestions"])


def test_monitor_mode_reports_but_never_acts(make_rig):
    rig = make_rig("muddy", mode="monitor")
    assert wait_for(lambda: rig.engine.snapshot()["headline"]["level"] == "attention")
    time.sleep(3)
    snap = rig.engine.snapshot()
    assert snap["suggestions"] == []  # nothing proposed in monitor mode
    assert "Muddy" in snap["headline"]["text"]
    assert rig.writes() == []


def test_suggest_mode_waits_for_a_person(make_rig):
    rig = make_rig("muddy", mode="suggest")
    assert wait_for(lambda: has_suggestion(rig))
    time.sleep(2)
    assert rig.writes() == []  # still nothing written
    card = next(s for s in rig.engine.snapshot()["suggestions"] if s["id"] == "eq:250:cut")
    assert card["can_apply"] and card["button"].startswith("Cut 250 Hz")

    ok, message = rig.engine.apply("eq:250:cut")
    assert ok, message
    assert wait_for(lambda: rig.gain_db() < -0.5)
    assert any("You approved it: lowered 250 Hz" in e["text"] for e in rig.engine.snapshot()["events"])


def test_auto_mode_corrects_then_stops_within_limits(make_rig):
    rig = make_rig("muddy", mode="suggest")
    assert rig.engine.set_mode("auto")[0]
    assert wait_for(lambda: rig.gain_db() <= -2.0, timeout=30)
    time.sleep(6)  # give it every chance to overshoot
    final = rig.gain_db()
    assert -4.0 <= final <= -2.0, final  # never past the 4 dB cut limit
    count = len(rig.writes())
    time.sleep(4)
    assert len(rig.writes()) == count  # and it stays put once things sound right
    assert all(abs(eq_gain_to_db(v[0]) - round(eq_gain_to_db(v[0]) * 4) / 4) < 0.1
               for a, v in rig.sim.received if a == EQ_250)  # whole console steps
    # it only touched the EQ bands at the problem frequencies (250 Hz and the
    # smaller 500 Hz bump in this scenario), nothing else on the console
    assert {a for a, _ in rig.writes()} <= {EQ_250, EQ_500}
    assert -4.0 <= rig.gain_db(EQ_500) <= 0.0


def test_when_limits_stop_it_the_problem_stays_visible_and_explained(make_rig):
    rig = make_rig("muddy", mode="suggest")
    rig.engine.set_mode("auto")

    def stuck():
        cards = [s for s in rig.engine.snapshot()["suggestions"] if s["id"] == "eq:250:cut"]
        return bool(cards) and "Limit reached" in cards[0]["note"]

    assert wait_for(stuck, timeout=40)
    card = next(s for s in rig.engine.snapshot()["suggestions"] if s["id"] == "eq:250:cut")
    assert not card["can_apply"]  # a person must take over; the app won't go further
    assert rig.engine.snapshot()["headline"]["level"] == "attention"
    assert rig.gain_db() == pytest.approx(-4.0)


def test_auto_never_starts_automatically():
    settings = Settings(mode="auto")
    source = SyntheticSource("balanced")
    engine = Engine(settings, source, simulated=True)
    assert engine.mode == "suggest"


def test_hands_off_blocks_automatic_changes(make_rig):
    rig = make_rig("muddy", mode="suggest")
    rig.engine.set_hands_off(True)
    rig.engine.set_mode("auto")
    time.sleep(10)
    assert rig.writes() == []
    snap = rig.engine.snapshot()
    assert snap["hands_off"] is True
    ok, _ = rig.engine.apply("eq:250:cut")
    assert not ok


def test_a_person_moving_the_control_pauses_auto(make_rig):
    rig = make_rig("muddy", mode="suggest")
    rig.engine.set_mode("auto")
    assert wait_for(lambda: rig.gain_db() <= -1.0, timeout=30)
    # a volunteer drags that EQ band on the iPad
    rig.sim.set_local(EQ_250, db_to_eq_gain(-6.0))
    assert wait_for(lambda: any("by hand" in e["text"] for e in rig.engine.snapshot()["events"]))
    count = len(rig.writes())
    time.sleep(6)
    assert len(rig.writes()) == count  # app keeps its hands off the whole mix
    assert rig.gain_db() == pytest.approx(-6.0, abs=0.1)


def test_touching_any_main_control_pauses_auto_but_channel_faders_do_not(make_rig):
    rig = make_rig("muddy", mode="suggest")
    time.sleep(1)  # let /xremote settle
    # Riding a channel fader is normal mixing: no pause, no log noise.
    rig.sim.set_local("/ch/01/mix/fader", 0.5)
    time.sleep(1)
    assert not any("by hand" in e["text"] for e in rig.engine.snapshot()["events"])
    rig.engine.set_mode("auto")
    assert wait_for(lambda: len(rig.writes()) >= 1, timeout=30)
    # Someone moves the main fader, which the app has not touched.
    rig.sim.set_local("/main/st/mix/fader", 0.7)
    assert wait_for(lambda: any("by hand" in e["text"] for e in rig.engine.snapshot()["events"]))
    count = len(rig.writes())
    time.sleep(5)
    assert len(rig.writes()) == count


def test_revert_puts_everything_back_exactly(make_rig):
    rig = make_rig("muddy", mode="suggest")
    original = rig.sim.state[EQ_250]
    assert wait_for(lambda: has_suggestion(rig))
    assert rig.engine.apply("eq:250:cut")[0]
    assert wait_for(lambda: rig.sim.state[EQ_250] != original)
    assert rig.engine.snapshot()["mixes"][0]["app_changes"]  # the dashboard can list it
    assert rig.engine.revert_all()[0]
    assert wait_for(lambda: rig.sim.state[EQ_250] == original)
    assert rig.engine.snapshot()["mixes"][0]["app_changes"] == []


def test_revert_works_even_when_hands_off(make_rig):
    rig = make_rig("muddy", mode="suggest")
    original = rig.sim.state[EQ_250]
    assert wait_for(lambda: has_suggestion(rig))
    rig.engine.apply("eq:250:cut")
    rig.engine.set_hands_off(True)
    assert rig.engine.revert_all()[0]
    assert wait_for(lambda: rig.sim.state[EQ_250] == original)


def test_balanced_room_says_listening_then_balanced_and_proposes_nothing(make_rig):
    rig = make_rig("balanced", mode="suggest")
    assert wait_for(lambda: rig.engine.snapshot()["audio"]["bands"])
    assert rig.engine.snapshot()["headline"]["text"] == "Listening"
    assert wait_for(lambda: rig.engine.snapshot()["headline"]["text"] == "Sounds balanced", 20)
    snap = rig.engine.snapshot()
    assert snap["suggestions"] == []
    assert snap["headline"] == {"level": "good", "text": "Sounds balanced"}


def test_clipping_pauses_automatic_changes(make_rig):
    rig = make_rig("clipping", mode="suggest")
    rig.engine.set_mode("auto")
    assert wait_for(lambda: rig.engine.snapshot()["headline"]["level"] == "problem")
    time.sleep(4)
    assert rig.writes() == []


def test_nudge_moves_the_stream_mix_within_limits(make_rig):
    rig = make_rig("balanced", mode="suggest", stream_matrix=2)
    assert rig.engine.snapshot()["mixes"][1]["label"].startswith("Stream mix (Matrix 2)")
    assert rig.engine.nudge("stream", -2.0)[0]
    assert wait_for(lambda: rig.sim.state["/mtx/02/mix/fader"] < 0.75)
    # six dB is the most it may go down from where it started
    for _ in range(6):
        rig.engine.nudge("stream", -3.0)
    ok, reason = rig.engine.nudge("stream", -3.0)
    assert not ok and "Limit reached" in reason


def test_main_fader_can_never_be_pushed_above_ceiling(make_rig):
    rig = make_rig("balanced", mode="suggest", fader_max_up_db=6.0)
    results = [rig.engine.nudge("main", 3.0)[0] for _ in range(4)]
    assert results[:2] == [True, True]  # 0 -> +3 -> +5 (ceiling)
    assert results[2:] == [False, False]


def test_without_a_console_it_still_listens_and_never_writes(make_rig):
    rig = make_rig("muddy", mode="suggest", x32_host="")
    assert wait_for(lambda: rig.engine.snapshot()["audio"]["bands"])
    snap = rig.engine.snapshot()
    assert snap["console"]["configured"] is False
    rig.engine.set_mode("auto")
    time.sleep(3)
    assert rig.writes() == []


def test_unreachable_console_blocks_changes():
    sim = X32Simulator().start()
    try:
        source = SyntheticSource("muddy")
        engine = Engine(
            Settings(x32_host="127.0.0.1", persist_seconds=1.5, mode="suggest"),
            source, x32_port=9, simulated=True, advisor_overrides=FAST,
        )
        engine.start()
        try:
            engine.set_mode("auto")
            assert wait_for(lambda: engine.snapshot()["headline"]["text"] == "Can't reach the X32", 10)
            time.sleep(4)
            assert engine.snapshot()["console"]["online"] is False
            assert sim.received == []
        finally:
            engine.stop()
    finally:
        sim.stop()


PUT_BACK_IN_AUTO = ("Put everything back done. Switched to Suggest so the app doesn't redo its "
                    "changes. Switch Auto back on when you're ready.")


def test_put_everything_back_in_auto_switches_to_suggest(make_rig):
    rig = make_rig("muddy", mode="suggest")
    original = rig.sim.state[EQ_250]
    rig.engine.set_mode("auto")
    assert wait_for(lambda: rig.gain_db() <= -1.0, timeout=30)
    assert rig.engine.revert_all() == (True, "")
    assert rig.engine.mode == "suggest"
    assert rig.engine.snapshot()["events"][0]["text"] == PUT_BACK_IN_AUTO
    assert wait_for(lambda: rig.sim.state[EQ_250] == original)
    count = len(rig.writes())
    time.sleep(3)  # longer than Auto needs between moves
    assert len(rig.writes()) == count  # the cut is not made again


def test_put_everything_back_in_suggest_stays_in_suggest(make_rig):
    rig = make_rig("muddy", mode="suggest")
    assert wait_for(lambda: has_suggestion(rig))
    assert rig.engine.apply("eq:250:cut")[0]
    assert rig.engine.revert_all() == (True, "")
    assert rig.engine.mode == "suggest"
    assert not any(e["text"] == PUT_BACK_IN_AUTO for e in rig.engine.snapshot()["events"])


def test_put_everything_back_while_offline_keeps_the_undo(make_rig, monkeypatch):
    rig = make_rig("muddy", mode="suggest")
    original = rig.sim.state[EQ_250]
    assert wait_for(lambda: has_suggestion(rig))
    assert rig.engine.apply("eq:250:cut")[0]
    assert wait_for(lambda: rig.sim.state[EQ_250] != original)
    client = rig.engine.client
    monkeypatch.setattr(type(client), "online", property(lambda self: False))
    assert rig.engine.revert_all() == (False, "Can't reach the console, so nothing was put back.")
    assert rig.engine.snapshot()["can_undo"] is True
    monkeypatch.undo()
    assert rig.engine.revert_all() == (True, "")
    assert wait_for(lambda: rig.sim.state[EQ_250] == original)


class FakeClient:
    """Enough of a console for the engine to write to, without any network."""

    online = True
    info: dict = {}

    def __init__(self):
        self.sent = []

    def cached(self, address):
        return (0.5,)

    def set(self, address, value):
        self.sent.append((address, value))


def channel_auto_write(engine, n, now):
    from ai.safety import Origin, Plan

    proposal = {"address": f"/ch/{n:02d}/eq/1/g", "_kind": "eq", "_current": 0.0,
                "_label": f"125 Hz on Ch {n} Kick", "_channel": n, "title": "Too boomy"}
    engine._write(proposal, Plan(True, -1.0, -1.0), Origin.AUTO, now)


def test_runaway_brake_after_channel_changes_does_not_blame_the_microphone(tmp_path, monkeypatch):
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True,
                    channels_file=tmp_path / "channels.json")
    engine.client = FakeClient()
    engine.mode = "auto"
    monkeypatch.setattr(engine.channel_help, "may_write", lambda address: True)
    for i in range(12):
        channel_auto_write(engine, 1 + i, 100.0 + i)
    assert engine.mode == "suggest"
    assert engine._events[0]["text"] == (
        "Automatic mode paused itself after many changes in a short time. Check the mix and the "
        "channel list, then switch it back on if all is well.")


def test_one_channel_error_is_skipped_without_stopping_the_tick(tmp_path, monkeypatch, caplog):
    from ai.advisor import Suggestion

    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True,
                    channels_file=tmp_path / "channels.json")
    engine.client = FakeClient()
    found = [Suggestion(id="ch9:cut125", kind="eq", severity="notice", title="Ch 9 Kick: too boomy",
                        detail="", target="ch:9", param="eq", centre_hz=125, delta_db=-2.0)]
    monkeypatch.setattr(engine.channel_help, "findings", lambda now: found)

    def broken(n):
        raise KeyError("channel 9 went away")

    monkeypatch.setattr(engine.channel_help, "channel_target", broken)
    engine.tick()
    assert [p["id"] for p in engine._proposals] == ["nomic"]
    assert "channel 9 went away" in caplog.text


def test_a_failed_automatic_channel_write_is_logged_and_the_tick_goes_on(tmp_path, monkeypatch, caplog):
    from ai.safety import Plan

    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True,
                    channels_file=tmp_path / "channels.json")
    engine.mode = "auto"
    proposal = {"id": "ch9:cut125", "_channel": 9, "_auto_ok": True, "_plan": Plan(True, -1.0, -1.0)}
    monkeypatch.setattr(engine, "_resolve_all", lambda findings, now, stale: [dict(proposal)])
    monkeypatch.setattr(engine, "_channel_auto_allowed", lambda: True)

    def broken(*args):
        raise OSError("network down")

    monkeypatch.setattr(engine, "_write", broken)
    engine.tick()
    assert "network down" in caplog.text
    assert engine._proposals == [{"id": "ch9:cut125", "_channel": 9}]  # cleaned up as usual


def test_the_snapshot_says_when_the_room_has_been_heard_long_enough(make_rig):
    rig = make_rig("balanced")
    assert wait_for(lambda: rig.engine.snapshot()["audio"]["bands"])
    assert rig.engine.snapshot()["audio"]["settled"] is False
    assert wait_for(lambda: rig.engine.snapshot()["audio"]["settled"], 20)
