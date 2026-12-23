"""Channel EQ help end to end: real engine, simulated X32 with playback on 17-24."""

import threading
import time

import pytest

from ai.safety import Origin
from app.engine import TICK_SECONDS, Engine
from app.settings import Settings
from audio.sources import SyntheticSource
from mixer import x32_channels as xc
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import db_to_eq_gain, eq_gain_to_db, hz_to_eq_freq

LISTEN_FAST = dict(settle_s=0.3, dwell_s=0.6)
# A kick is meant to have far more low end than the rest, so it takes a big
# bump at 125 Hz before it sounds boomy for a kick.
BOOMY = {125: 20.0}


def wait_for(condition, timeout=20.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(step)
    return False


class Rig:
    def __init__(self, path, mode="monitor", stepped=False):
        # Channels 17-24 are playback. A stepped console keeps frequency and Q in its own steps.
        self.engine = None
        self.sim = X32Simulator(routing=(0, 1, 18, 3), stepped=stepped).start()
        try:  # a rig that fails to start must not leave its threads running
            self.engine = Engine(
                Settings(x32_host=self.sim.host, mode="suggest" if mode == "auto" else mode,
                         min_interval_s=1.0),
                SyntheticSource("balanced"), x32_port=self.sim.port, simulated=True,
                channels_file=path, listener_overrides=LISTEN_FAST,
            )
            self.engine.start()
            if mode == "auto":
                assert self.engine.set_mode("auto")[0]
            assert wait_for(lambda: self.engine.snapshot()["console"]["online"])
            assert wait_for(lambda: len(self.snap()["channel_help"]["channels"]) == 31)  # 7-8 are one
        except BaseException:
            self.close()
            raise

    def snap(self):
        return self.engine.snapshot()

    def suggestion(self, suggestion_id):
        return next((s for s in self.snap()["suggestions"] if s["id"] == suggestion_id), None)

    def row(self, n):
        return next(r for r in self.snap()["channel_help"]["channels"] if r["n"] == n)

    def confirm(self, kinds):
        """Confirm the list: the given kinds, Leave alone for everything else."""
        rows = self.snap()["channel_help"]["channels"]
        everything = {r["n"]: kinds.get(r["n"], "leave_alone") for r in rows}
        names = {r["n"]: r["name"] for r in rows}
        assert self.engine.confirm_channels(everything, names) == (True, "")

    def flatten(self, n):
        """The console starts with channel n flat (no pushes, as if it always was)."""
        with self.sim._lock:
            for band in xc.EQ_BANDS:
                self.sim.state[f"/ch/{n:02d}/eq/{band}/g"] = 0.5
            self.sim.state[f"/ch/{n:02d}/preamp/hpon"] = 0

    def band_at_125(self, n):
        """Make band 1 a parametric band at 125 Hz, 0 dB (it starts as a low cut)."""
        self.set_band(n, 1, 125)

    def set_band(self, n, band, hz, gain_db=0.0):
        """A parametric band, set on the console before the app reads it."""
        with self.sim._lock:
            self.sim.state[f"/ch/{n:02d}/eq/{band}/type"] = 2
            self.sim.state[f"/ch/{n:02d}/eq/{band}/f"] = xc.encode(f"eq{band}_f", hz)[1]
            self.sim.state[f"/ch/{n:02d}/eq/{band}/g"] = db_to_eq_gain(gain_db)

    def writes(self, prefix=""):
        return [w for w in list(self.sim.received) if w[0].startswith(prefix)]

    def close(self):
        if self.engine is not None:
            self.engine.stop()
        self.sim.stop()


@pytest.fixture
def make_rig(tmp_path):
    rigs = []

    def factory(mode="monitor", stepped=False):
        rig = Rig(tmp_path / "channels.json", mode, stepped)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.close()


def test_nothing_happens_until_the_list_is_confirmed(make_rig):
    rig = make_rig(mode="suggest")
    assert wait_for(lambda: rig.snap()["channel_help"]["needs_setup"])
    time.sleep(2)
    assert rig.writes("/ch/") == [] and rig.writes("/-prefs/rta") == []
    assert not any(s["id"].startswith(("preset:", "ch")) for s in rig.snap()["suggestions"])


def test_flat_channel_gets_a_preset_offer_and_apply_writes_it(make_rig, tmp_path):
    rig = make_rig(mode="suggest")
    rig.confirm({5: "acoustic_guitar"})
    assert (tmp_path / "channels.json").exists()
    rig.flatten(5)
    assert wait_for(lambda: rig.suggestion("preset:5"))
    offer = rig.suggestion("preset:5")
    assert offer["title"] == "Ch 5 Acoustic guitar: starting EQ available"
    assert offer["target"] == "ch:5" and offer["button"] == "Apply starting EQ"
    assert offer["auto"] is False and offer["can_apply"] is True
    assert offer["changes"][0] == {"what": "Low cut", "before": "Off", "after": "100 Hz"}
    assert rig.row(5)["flat"] is True
    assert rig.engine.apply("preset:5") == (True, "")
    assert wait_for(lambda: rig.sim.state["/ch/05/preamp/hpon"] == 1)
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/05/eq/2/g"]) == pytest.approx(-2.0))
    # The old low cut band becomes a flat parametric (the last write).
    assert wait_for(lambda: rig.sim.state["/ch/05/eq/1/type"] == 2)
    assert isinstance(rig.writes("/ch/05/eq/1/type")[-1][1][0], int)
    assert any("You approved a starting EQ for Ch 5 Acoustic guitar: low cut 100 Hz, "
               "\u22122 dB at 250 Hz, +1.5 dB at 5 kHz." == e["text"] for e in rig.snap()["events"])
    assert wait_for(lambda: rig.suggestion("preset:5") is None)
    assert wait_for(lambda: rig.row(5)["changes"] != [])
    assert {"what": "250 Hz", "delta_db": -2.0} in rig.row(5)["changes"]


def test_preset_never_applies_in_auto(make_rig):
    rig = make_rig(mode="auto")
    rig.confirm({5: "acoustic_guitar"})
    rig.flatten(5)
    assert wait_for(lambda: rig.suggestion("preset:5"))
    time.sleep(2)
    assert rig.sim.state["/ch/05/preamp/hpon"] == 0
    assert rig.writes("/ch/05/preamp") == []


def test_boomy_kick_is_cut_in_auto_then_undo_puts_it_back(make_rig):
    rig = make_rig(mode="auto")
    rig.band_at_125(9)
    rig.sim.channel_tone[9] = BOOMY
    rig.confirm({9: "kick"})
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) < -0.5, timeout=30)
    assert any(e["text"].startswith("Automatically lowered 125 Hz on Ch 9 Kick by 1 dB")
               for e in rig.snap()["events"])
    assert rig.engine.revert_all()[0]
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) == pytest.approx(0.0, abs=0.01))


def test_channel_suggestion_in_suggest_mode_names_the_channel(make_rig):
    rig = make_rig(mode="suggest")
    rig.band_at_125(9)
    rig.sim.channel_tone[9] = BOOMY
    rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.suggestion("ch9:cut125"), timeout=30)
    s = rig.suggestion("ch9:cut125")
    assert s["title"] == "Ch 9 Kick: too boomy around 125 Hz" and s["target"] == "ch:9"
    assert s["button"] == "Cut 125 Hz on Ch 9 Kick by 2 dB"
    assert rig.engine.apply("ch9:cut125") == (True, "")
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) == pytest.approx(-2.0))


def test_leave_alone_and_playback_are_never_written(make_rig):
    rig = make_rig(mode="auto")
    for n in (9, 18, 5):
        rig.band_at_125(n)
    rig.sim.channel_tone[18] = BOOMY
    rig.sim.channel_tone[9] = BOOMY
    rig.sim.channel_tone[5] = BOOMY
    rig.confirm({9: "kick", 5: "leave_alone"})
    assert wait_for(lambda: rig.writes("/ch/09/eq"), timeout=30)
    assert rig.writes("/ch/18/") == [] and rig.writes("/ch/05/") == []
    assert rig.row(18)["status"] == "playback" and rig.row(5)["status"] == "leave_alone"
    assert not rig.engine.channel_help.may_write("/ch/05/eq/1/g")
    assert not rig.engine.channel_help.may_write("/ch/18/eq/1/g")
    assert rig.engine.channel_help.may_write("/ch/09/eq/1/g")
    assert rig.engine.channel_help.may_write("/main/st/eq/1/g")


def test_linked_pair_writes_both_and_hand_change_holds_both(make_rig):
    rig = make_rig(mode="suggest")
    rig.confirm({7: "keys"})
    rig.flatten(7)
    rig.flatten(8)
    assert rig.row(7)["partner"] == 8
    assert wait_for(lambda: rig.suggestion("preset:7"))
    assert rig.engine.apply("preset:7") == (True, "")
    addresses = [a[len("/ch/07"):] for a in xc.eq_addresses(7)]

    def same():
        return all(rig.sim.state["/ch/07" + a] == rig.sim.state["/ch/08" + a] for a in addresses)

    assert wait_for(lambda: rig.sim.state["/ch/08/preamp/hpon"] == 1 and same())
    assert eq_gain_to_db(rig.sim.state["/ch/08/eq/2/g"]) == pytest.approx(-1.5)
    time.sleep(0.3)
    rig.sim.set_local("/ch/08/eq/2/g", db_to_eq_gain(-4.0))  # someone on the console

    def refused():
        engine = rig.engine
        with engine._lock:
            plan = engine.guard.plan("/ch/07/eq/2/g", "eq", -1.5, -1.0, Origin.AUTO, engine._clock())
        return not plan.allowed and "by hand" in plan.reason

    assert wait_for(refused)
    assert any(e["text"].startswith("Someone changed the EQ on Ch 7 Keys by hand")
               for e in rig.snap()["events"])


def test_rename_drops_pending_suggestions(make_rig):
    rig = make_rig(mode="suggest")
    rig.confirm({5: "acoustic_guitar"})
    rig.flatten(5)
    assert wait_for(lambda: rig.suggestion("preset:5"))
    rig.sim.set_local("/ch/05/config/name", "Guest")
    assert wait_for(lambda: rig.suggestion("preset:5") is None and rig.row(5)["status"] == "leave_alone")
    row = rig.row(5)
    assert row["name"] == "Guest" and row["confirmed"] is False
    assert rig.snap()["channel_help"]["needs_setup"] is True
    assert not rig.engine.channel_help.may_write("/ch/05/eq/2/g")


def test_mixer_page_spectrum_pauses_listening(make_rig):
    rig = make_rig(mode="suggest")
    rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.snap()["channel_help"]["listening"]["listening"])
    assert rig.engine.channels.set_rta_source("main") == (True, "")
    assert wait_for(lambda: rig.snap()["channel_help"]["listening"]["paused"] == "spectrum")
    assert rig.engine.channels.snapshot()["listening"]["paused"] == "spectrum"
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 72)
    time.sleep(1.0)
    assert rig.sim.state["/-prefs/rta/source"] == 72  # the person's choice stands


def test_one_auto_move_per_tick(make_rig):
    rig = make_rig(mode="suggest")
    for n in (9, 10):
        rig.band_at_125(n)
        rig.sim.channel_tone[n] = BOOMY
    rig.confirm({9: "kick", 10: "snare"})
    assert wait_for(lambda: rig.suggestion("ch9:cut125") and rig.suggestion("ch10:cut125"), timeout=30)

    times = []
    client = rig.engine.client
    original = client.set
    lock = threading.Lock()

    def recording_set(address, value):
        if address.startswith("/ch/") and address.endswith("/g"):
            with lock:
                times.append((time.monotonic(), address))
        original(address, value)

    client.set = recording_set
    assert rig.engine.set_mode("auto")[0]
    assert wait_for(lambda: len(times) >= 2, timeout=10)
    (t1, a1), (t2, a2) = times[:2]
    assert {a1, a2} == {"/ch/09/eq/1/g", "/ch/10/eq/1/g"}
    assert t2 - t1 >= TICK_SECONDS * 0.9


def test_undo_puts_gains_back_after_the_other_settings(make_rig):
    rig = make_rig(mode="suggest")
    rig.confirm({5: "acoustic_guitar"})
    assert wait_for(lambda: rig.suggestion("preset:5"))
    assert rig.engine.apply("preset:5") == (True, "")
    assert wait_for(lambda: rig.sim.state["/ch/05/eq/1/type"] == 2)  # the preset's last write
    time.sleep(0.2)
    before = len(rig.sim.received)
    assert rig.engine.revert_all()[0]
    assert wait_for(lambda: rig.sim.state["/ch/05/preamp/hpon"] == 0
                    and eq_gain_to_db(rig.sim.state["/ch/05/eq/2/g"]) == pytest.approx(0.0))
    undone = [a for a, _ in rig.sim.received[before:] if a.startswith("/ch/05/")]
    gains = [i for i, a in enumerate(undone) if a.endswith("/g")]
    others = [i for i, a in enumerate(undone) if not a.endswith("/g")]
    assert gains and others and min(gains) > max(others)
    assert rig.sim.state["/ch/05/eq/1/type"] == 0 and isinstance(rig.sim.state["/ch/05/eq/1/type"], int)


def test_start_fresh_offers_a_preset_on_a_shaped_channel(make_rig):
    rig = make_rig(mode="suggest")
    rig.sim.state["/ch/05/eq/3/g"] = db_to_eq_gain(3.0)  # someone already shaped it
    rig.confirm({5: "acoustic_guitar"})
    assert wait_for(lambda: rig.row(5)["flat"] is False)
    assert rig.suggestion("preset:5") is None
    assert rig.engine.offer_fresh(5) == (True, "")
    assert wait_for(lambda: rig.suggestion("preset:5"))
    assert not rig.engine.offer_fresh(18)[0]  # playback


def test_pausing_listening_gives_the_analyser_back(make_rig):
    rig = make_rig(mode="suggest")
    rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 10)
    assert rig.engine.set_channel_listening(False)[0]
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 72)
    assert rig.snap()["channel_help"]["listening"]["paused"] == "button"
    assert rig.engine.set_channel_listening(True)[0]
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 10)


def test_hands_off_during_a_visit_gives_the_analyser_back_at_once(make_rig):
    rig = make_rig(mode="auto")
    rig.band_at_125(9)
    rig.sim.channel_tone[9] = BOOMY
    rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 10)
    rig.engine.set_hands_off(True)
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 72, timeout=5)
    assert rig.snap()["channel_help"]["listening"]["paused"] == "hands_off"
    time.sleep(0.3)  # the position write follows the source
    before = len(rig.writes("/ch/")), len(rig.writes("/-prefs/rta"))
    time.sleep(2)
    assert (len(rig.writes("/ch/")), len(rig.writes("/-prefs/rta"))) == before


def muddy_keys(rig, partner_gain_db):
    """Keys L/R with band 2 at 250 Hz on both, and too much 250 Hz on Keys L."""
    rig.set_band(7, 2, 250)
    rig.set_band(8, 2, 250, partner_gain_db)
    rig.sim.channel_tone[7] = {250: 12.0}
    rig.confirm({7: "keys"})
    assert wait_for(lambda: rig.suggestion("ch7:cut250"), timeout=30)


def test_an_approved_cut_on_a_pair_writes_both_through_their_own_plans(make_rig):
    rig = make_rig(mode="suggest")
    muddy_keys(rig, 0.0)
    s = rig.suggestion("ch7:cut250")
    assert s["can_apply"] is True and s["button"] == "Cut 250 Hz on Ch 7 Keys by 2 dB"
    assert rig.engine.apply("ch7:cut250") == (True, "")
    for n in (7, 8):
        address = f"/ch/{n:02d}/eq/2/g"
        assert wait_for(lambda: eq_gain_to_db(rig.sim.state[address]) == pytest.approx(-2.0))
        assert rig.engine.guard.baseline(address) == pytest.approx(0.0)  # each has its own record


def test_a_pair_whose_eqs_differ_is_not_changed(make_rig):
    rig = make_rig(mode="suggest")
    muddy_keys(rig, -6.0)  # someone set Keys R on its own
    s = rig.suggestion("ch7:cut250")
    differ = ("Ch 7 and Ch 8 have different EQ, so the app won't change them. "
              "Make them match on the board.")
    assert s["can_apply"] is False and s["note"] == differ
    assert rig.engine.apply("ch7:cut250") == (False, differ)
    rig.engine.set_mode("auto")
    time.sleep(1.5)
    assert rig.writes("/ch/07/eq") == [] and rig.writes("/ch/08/eq") == []


def test_a_preset_on_a_stepped_console_is_not_a_hand_change_and_undo_restores_it(make_rig):
    rig = make_rig(mode="suggest", stepped=True)
    rig.confirm({5: "acoustic_guitar"})
    assert wait_for(lambda: rig.suggestion("preset:5"))
    settings = [a for a in xc.eq_addresses(5) if a.endswith(("/f", "/q", "/hpf"))]
    original = {a: rig.sim.state[a] for a in settings}
    assert rig.engine.apply("preset:5") == (True, "")
    assert wait_for(lambda: rig.sim.state["/ch/05/eq/1/type"] == 2)  # the preset's last write
    rig.engine.channels._fetch(xc.eq_addresses(5))  # the regular re-read, now
    rig.engine.client.get("/info", timeout=2)  # every reply before it has been handled
    events = [e["text"] for e in rig.snap()["events"]]
    assert not any(t.startswith("Someone changed the EQ") for t in events)
    engine = rig.engine
    with engine._lock:
        plan = engine.guard.plan("/ch/05/eq/2/g", "eq", -2.0, -1.0, Origin.AUTO, engine._clock())
    assert "by hand" not in plan.reason
    assert rig.engine.revert_all()[0]
    assert wait_for(lambda: {a: rig.sim.state[a] for a in settings} == original)


def test_put_everything_back_is_offered_for_a_settings_only_change(make_rig):
    rig = make_rig(mode="suggest")
    assert rig.snap()["can_undo"] is False
    rig.engine.guard.commit_setting("/ch/05/preamp/hpon", 0, 1, rig.engine._clock())
    assert rig.snap()["can_undo"] is True
    assert all(r["changes"] == [] for r in rig.snap()["channel_help"]["channels"])
    assert rig.engine.revert_all()[0]
    assert rig.snap()["can_undo"] is False


@pytest.mark.parametrize("broken", ["tick", "findings"])
def test_a_channel_error_does_not_stop_the_main_mix(tmp_path, monkeypatch, caplog, broken):
    engine = Engine(Settings(), SyntheticSource("balanced"), simulated=True,
                    channels_file=tmp_path / "channels.json")

    def fail(*args):
        raise OSError("reconnecting")

    monkeypatch.setattr(engine.channel_help, broken, fail)
    engine.tick()
    assert [f.id for f in engine._findings] == ["nomic"]
    assert "reconnecting" in caplog.text


def test_a_preset_is_not_offered_to_apply_under_hands_off_or_offline(make_rig, monkeypatch):
    rig = make_rig(mode="suggest")
    rig.confirm({5: "acoustic_guitar"})
    rig.flatten(5)
    assert wait_for(lambda: (rig.suggestion("preset:5") or {}).get("can_apply"))
    rig.engine.set_hands_off(True)
    assert wait_for(lambda: rig.suggestion("preset:5")["can_apply"] is False)
    assert rig.suggestion("preset:5")["note"] == "Hands off is on, so nothing will be changed."
    rig.engine.set_hands_off(False)
    assert wait_for(lambda: rig.suggestion("preset:5")["can_apply"] is True)
    monkeypatch.setattr(type(rig.engine.client), "online", property(lambda self: False))
    assert wait_for(lambda: rig.suggestion("preset:5")["can_apply"] is False)
    assert rig.suggestion("preset:5")["note"] == \
        "Can't read the console right now, so nothing can be changed."


def test_a_channel_not_heard_yet_is_waiting_not_listening(make_rig):
    rig = make_rig()  # Watch: nothing is borrowed
    for n in (5, 9):
        rig.set_band(n, 2, 500, -2.0)  # already shaped, so no starting EQ is on offer
    rig.confirm({5: "acoustic_guitar", 9: "kick"})
    assert wait_for(lambda: rig.row(5)["status"] == "waiting")
    assert rig.row(9)["status"] == "waiting"
    assert rig.engine.set_mode("suggest")[0]

    def one_listening_the_other_waiting():
        rows = {r["n"]: r["status"] for r in rig.snap()["channel_help"]["channels"]}
        return sorted([rows[5], rows[9]]) == ["listening", "waiting"]

    assert wait_for(one_listening_the_other_waiting)


def test_put_everything_back_in_auto_does_not_redo_the_channel_cut(make_rig):
    rig = make_rig(mode="auto")
    rig.band_at_125(9)
    rig.sim.channel_tone[9] = BOOMY
    rig.confirm({9: "kick"})
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) < -0.5, timeout=30)
    assert rig.engine.revert_all() == (True, "")
    assert rig.snap()["mode"] == "suggest"
    assert rig.snap()["events"][0]["text"].startswith("Put everything back done. Switched to Suggest")
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) == pytest.approx(0.0, abs=0.01))
    count = len(rig.writes("/ch/09/eq"))
    assert wait_for(lambda: rig.suggestion("ch9:cut125"), timeout=30)  # heard again: suggested only
    time.sleep(1.5)  # longer than Auto needs between moves
    assert len(rig.writes("/ch/09/eq")) == count


def test_channel_auto_waits_while_main_is_muted(make_rig):
    rig = make_rig(mode="auto")
    rig.sim.set_local("/main/st/mix/on", 0)
    rig.band_at_125(9)
    rig.sim.channel_tone[9] = BOOMY
    rig.confirm({9: "kick"})
    assert wait_for(lambda: rig.suggestion("ch9:cut125"), timeout=30)
    time.sleep(1.5)  # longer than Auto needs between moves
    assert rig.writes("/ch/09/eq") == []
    rig.sim.set_local("/main/st/mix/on", 1)
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/ch/09/eq/1/g"]) < -0.5, timeout=30)


def test_a_spectrum_choice_in_watch_does_not_pause_listening(make_rig):
    rig = make_rig()  # Watch: nothing is borrowed
    rig.confirm({9: "kick"})
    assert rig.engine.channels.set_rta_source("main") == (True, "")
    time.sleep(TICK_SECONDS * 3)
    assert rig.snap()["channel_help"]["listening"]["paused"] is None


def test_a_setup_made_from_an_old_list_is_refused(make_rig):
    rig = make_rig(mode="suggest")
    rows = rig.snap()["channel_help"]["channels"]
    kinds = {r["n"]: ("acoustic_guitar" if r["n"] == 5 else "leave_alone") for r in rows}
    names = {r["n"]: r["name"] for r in rows}
    rig.sim.set_local("/ch/05/config/name", "Guest")  # renamed while the dialog was open
    assert wait_for(lambda: rig.row(5)["name"] == "Guest")
    changed = "The channel list changed while you were choosing. Please check it again."
    assert rig.engine.confirm_channels(kinds, names) == (False, changed)
    assert rig.row(5)["confirmed"] is False and rig.snap()["channel_help"]["needs_setup"]
    names[5] = "Guest"
    assert rig.engine.confirm_channels(kinds, names) == (True, "")
    assert rig.row(5)["kind"] == "acoustic_guitar" and rig.row(5)["confirmed"]
