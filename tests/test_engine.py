import pytest

from ai.advisor import Settings
from ai.engine import AssistantEngine, EngineError, Mode
from audio import synthetic
from audio.bands import analyze_block
from audio.synthetic import EqBand, FakeRoom
from mixer import scales

from .conftest import wait_for

STEP_S = 16384 / 48000


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def room_for(console, profile):
    """A fake room that plays through the simulated console's Main fader and EQ."""
    def mixer():
        state = console.snapshot()
        bands = [EqBand(scales.eq_freq_to_hz(state[f"/main/st/eq/{b}/f"]),
                        scales.eq_gain_to_db(state[f"/main/st/eq/{b}/g"]),
                        scales.eq_q_to_value(state[f"/main/st/eq/{b}/q"]),
                        int(state[f"/main/st/eq/{b}/type"])) for b in range(1, 7)]
        return scales.fader_to_db(state["/main/st/mix/fader"]), bands
    return FakeRoom(profile, pace=False, seed=7, mixer=mixer)


def listen(engine, room, clock, seconds):
    for _ in range(int(seconds / STEP_S)):
        clock.t += STEP_S
        engine.process(analyze_block(room.read(), 48000, timestamp=clock.t))


def eq_db(console, band):
    # The console stores 32-bit floats; round to its 0.25 dB EQ steps.
    return round(scales.eq_gain_to_db(console.value(f"/main/st/eq/{band}/g")) * 4) / 4 + 0.0


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(client, clock):
    eng = AssistantEngine(client, Settings(target_level_db=-24.0), clock=clock)
    assert eng.refresh_mixer()
    return eng


def test_balanced_room_needs_nothing(engine, console, clock):
    listen(engine, room_for(console, "balanced"), clock, 8)
    state = engine.state()
    assert state["status"] == "Sounds balanced"
    assert state["suggestions"] == []


def test_waits_before_judging(engine, console, clock):
    listen(engine, room_for(console, "muddy"), clock, 1)
    assert engine.state()["status"] == "Listening"


def test_muddy_room_suggests_cutting_250(engine, console, clock):
    listen(engine, room_for(console, "muddy"), clock, 8)
    suggestions = engine.state()["suggestions"]
    assert suggestions, engine.state()
    first = suggestions[0]
    assert "250 Hz" in first["title"]
    assert first["kind"] == "eq"
    assert -1.5 <= first["change_db"] < 0


def test_monitor_mode_never_changes_the_console(engine, console, clock):
    listen(engine, room_for(console, "muddy"), clock, 30)
    suggestion = engine.state()["suggestions"][0]
    with pytest.raises(EngineError):
        engine.approve(suggestion["id"])
    assert eq_db(console, 2) == 0.0


def test_approve_in_suggest_mode(engine, console, clock):
    engine.set_mode("suggest")
    listen(engine, room_for(console, "muddy"), clock, 8)
    suggestion = engine.state()["suggestions"][0]
    engine.approve(suggestion["id"])
    assert wait_for(lambda: eq_db(console, 2) == pytest.approx(suggestion["change_db"]))
    entry = engine.state()["log"][0]
    assert entry["by"] == "Approved"
    assert entry["control"] == "Main (room) EQ band 2"


def test_dismiss_snoozes_a_suggestion(engine, console, clock):
    engine.set_mode("suggest")
    room = room_for(console, "muddy")
    listen(engine, room, clock, 8)
    first = engine.state()["suggestions"][0]
    engine.dismiss(first["id"])
    listen(engine, room, clock, 5)
    assert first["title"] not in [s["title"] for s in engine.state()["suggestions"]]
    listen(engine, room, clock, 100)
    assert first["title"] in [s["title"] for s in engine.state()["suggestions"]]


def test_auto_mode_fixes_a_muddy_room_within_limits(engine, console, clock):
    engine.set_mode("auto")
    room = room_for(console, "muddy")
    history = []
    for _ in range(40):
        listen(engine, room, clock, 3)
        history.append(eq_db(console, 2))
    # It cut 250 Hz, in small steps, never past the total limit...
    steps = [b - a for a, b in zip(history, history[1:]) if b != a]
    assert steps and all(-1.5 <= s < 0 for s in steps)
    assert -6.0 <= history[-1] < -2.0
    # ...and the room now sounds balanced.
    assert abs(engine.state()["bands"][2]["deviation_db"]) <= 4.0
    assert all(entry["by"] in ("Auto", "You") for entry in engine.state()["log"])


def test_auto_respects_the_total_limit(engine, console, clock, monkeypatch):
    monkeypatch.setitem(synthetic.PROFILES, "very muddy", {"bands": {250: 25.0}})
    engine.set_mode("auto")
    listen(engine, room_for(console, "very muddy"), clock, 200)
    assert eq_db(console, 2) == pytest.approx(-6.0)
    notices = engine.state()["notices"]
    assert any("the most allowed" in n["detail"] for n in notices)


def test_auto_waits_between_moves_on_one_control(engine, console, clock):
    engine.set_mode("auto")
    room = room_for(console, "muddy")
    listen(engine, room, clock, 8)
    first = eq_db(console, 2)
    assert first < 0
    listen(engine, room, clock, 6)  # less than the 10 s auto interval
    assert eq_db(console, 2) == first


def test_too_loud_suggests_fader_down(engine, console, clock):
    listen(engine, room_for(console, "loud"), clock, 8)
    fader = [s for s in engine.state()["suggestions"] if s["kind"] == "fader"]
    assert fader and fader[0]["change_db"] == pytest.approx(-1.0)
    assert fader[0]["title"] == "Room is too loud"


def test_no_level_suggestions_without_a_target(client, console, clock):
    eng = AssistantEngine(client, Settings(), clock=clock)
    eng.refresh_mixer()
    listen(eng, room_for(console, "loud"), clock, 8)
    assert not [s for s in eng.state()["suggestions"] if s["kind"] == "fader"]


def test_silence_changes_nothing(engine, console, clock):
    engine.set_mode("auto")
    listen(engine, room_for(console, "silent"), clock, 30)
    assert engine.state()["status"] == "Quiet: waiting for sound"
    assert engine.state()["suggestions"] == []
    assert scales.fader_to_db(console.value("/main/st/mix/fader")) == pytest.approx(0.0, abs=0.1)


def test_mic_overload_blocks_changes(engine, console, clock):
    engine.set_mode("auto")
    listen(engine, room_for(console, "clipping"), clock, 30)
    state = engine.state()
    assert state["status"] == "Measurement mic is overloading"
    assert state["suggestions"] == []
    assert state["level"]["clipping"]
    assert all(eq_db(console, b) == 0.0 for b in range(1, 7))


def test_muted_main_means_no_suggestions(engine, console, clock):
    console.surface_change("/main/st/mix/on", 0)
    assert wait_for(lambda: engine.client.cached("/main/st/mix/on") == 0)
    listen(engine, room_for(console, "muddy"), clock, 8)
    assert engine.state()["status"] == "Main (room) is muted"


def test_hands_off(engine, console, clock):
    engine.set_mode("auto")
    room = room_for(console, "muddy")
    listen(engine, room, clock, 2)
    engine.hands_off()
    assert engine.mode is Mode.MONITOR
    listen(engine, room, clock, 60)
    assert eq_db(console, 2) == 0.0
    assert "Hands off" in engine.state()["log"][0]["title"]


def test_ipad_change_is_respected(engine, ipad, console, clock):
    assert wait_for(lambda: len([m for m in console.received if m.address == "/xremote"]) >= 2)
    engine.set_mode("auto")
    room = room_for(console, "muddy")
    ipad.set("/main/st/eq/2/g", scales.db_to_eq_gain(1.0))  # a volunteer boosts it on the iPad
    assert wait_for(lambda: engine.state()["log"][0]["by"] == "Console / iPad")
    listen(engine, room, clock, 60)
    assert eq_db(console, 2) == pytest.approx(1.0)  # left alone for the override period
    listen(engine, room, clock, 90)
    assert eq_db(console, 2) < 1.0                  # then it carries on, from the person's setting
    assert eq_db(console, 2) >= 1.0 - 6.0


def test_undo_all(engine, console, clock):
    engine.set_mode("auto")
    listen(engine, room_for(console, "muddy"), clock, 60)
    assert eq_db(console, 2) < 0
    changed = engine.undo_all()
    assert changed >= 1
    assert wait_for(lambda: eq_db(console, 2) == 0.0)
    assert engine.mode is Mode.MONITOR


def test_set_level_target(engine, console, clock):
    with pytest.raises(EngineError):
        engine.set_level_target()
    listen(engine, room_for(console, "loud"), clock, 8)
    assert engine.set_level_target() == pytest.approx(-16.0, abs=0.5)
    listen(engine, room_for(console, "loud"), clock, 8)
    assert not [s for s in engine.state()["suggestions"] if s["kind"] == "fader"]


def test_without_a_console(clock):
    from mixer.x32 import X32Client
    with X32Client("127.0.0.1", 9) as lonely:
        eng = AssistantEngine(lonely, Settings(), clock=clock)
        assert not eng.refresh_mixer(timeout=0.1)
        listen(eng, FakeRoom("muddy", pace=False, seed=1), clock, 8)
        state = eng.state()
        assert state["status"] == "Listening (not connected to the X32)"
        assert state["mix"]["main"] is None
        with pytest.raises(EngineError):
            eng.undo_all()


def test_change_log_file(client, console, clock, tmp_path):
    path = tmp_path / "logs" / "changes.jsonl"
    eng = AssistantEngine(client, Settings(), clock=clock, log_path=path)
    eng.set_mode("suggest")
    assert path.read_text().count("\n") == 1
