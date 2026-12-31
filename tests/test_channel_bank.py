"""The Mixer page's backend, against the simulated console."""

import time

import pytest

from ai.safety import Origin
from app.channel_bank import same_setting
from app.engine import Engine
from app.settings import Settings
from audio.sources import SyntheticSource
from mixer import x32_channels as xc
from mixer.x32_meters import MeterFeed, INPUTS
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import db_to_eq_gain, db_to_fader, eq_gain_to_db, fader_to_db
from tests.test_channel_help import BOOMY
from tests.test_channel_help import Rig as HelpRig


def wait_for(condition, timeout=15.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(step)
    return False


class Rig:
    def __init__(self, routing=(0, 1, 2, 3), clock=None, ignore_writes=(), **settings):
        self.engine = None
        self.sim = X32Simulator(routing=routing, ignore_writes=ignore_writes).start()
        try:  # a rig that fails to start must not leave its threads running
            kwargs = {"clock": clock} if clock else {}
            self.engine = Engine(
                Settings(x32_host=self.sim.host, mode="monitor", **settings),
                SyntheticSource("balanced"), x32_port=self.sim.port, simulated=True, **kwargs,
            )
            self.engine.start()
            self.bank = self.engine.channels
            assert wait_for(lambda: self.engine.snapshot()["console"]["online"])
            assert wait_for(lambda: self.bank.overview()[8]["name"] == "Kick")
            assert wait_for(lambda: self.bank.buses()[15]["solo"] is not None)  # first full read done
        except BaseException:
            self.close()
            raise

    def writes(self, prefix=""):
        return [w for w in self.sim.received if w[0].startswith(prefix)]

    def close(self):
        if self.engine is not None:
            self.engine.stop()
        self.sim.stop()


@pytest.fixture
def make_rig():
    rigs = []

    def factory(*a, **kw):
        rig = Rig(*a, **kw)
        rigs.append(rig)
        return rig

    yield factory
    for r in rigs:
        r.close()


# --------------------------------------------------------------------- reading


def test_overview_lists_all_32_channels_with_names_and_levels(make_rig):
    rig = make_rig()
    channels = rig.bank.overview()
    assert [c["n"] for c in channels] == list(range(1, 33))
    kick = channels[8]
    assert kick["name"] == "Kick" and kick["muted"] is False
    assert kick["fader_db"] == pytest.approx(fader_to_db(0.6), abs=0.05)  # every third channel starts lower
    assert channels[0]["fader_db"] == pytest.approx(0.0, abs=0.05)
    assert channels[25]["name"] == ""  # unused channels have no name; the page shows "Ch 26"


def test_changes_made_on_the_board_or_another_ipad_appear(make_rig):
    rig = make_rig()
    time.sleep(0.3)
    rig.sim.set_local("/ch/09/mix/fader", db_to_fader(-12.0))
    rig.sim.set_local("/ch/09/mix/on", 0)
    rig.sim.set_local("/ch/09/config/name", "Kick In")
    assert wait_for(lambda: rig.bank.overview()[8]["name"] == "Kick In")
    kick = rig.bank.overview()[8]
    assert kick["fader_db"] == pytest.approx(-12.0, abs=0.1) and kick["muted"] is True


def test_detail_reads_eq_compressor_and_preamp(make_rig):
    rig = make_rig()
    rig.bank.ensure_detail(1)
    assert wait_for(lambda: rig.bank.detail(1)["eq"]["bands"][1]["f"] is not None
                    and rig.bank.detail(1)["preamp"]["gain_db"] is not None)
    d = rig.bank.detail(1)
    assert d["eq"]["on"] is True and len(d["eq"]["bands"]) == 4
    assert d["eq"]["bands"][1]["f"] == pytest.approx(400, abs=1)
    assert d["eq"]["bands"][1]["type_name"] == "Parametric"
    assert d["dyn"]["on"] is True and d["dyn"]["thr"] == -30.0 and d["dyn"]["ratio"] == 4.0
    assert d["preamp"] == {"available": True, "unlocked": False, "label": "local input 1", "index": 0,
                           "gain_db": 20.0, "reason": ""}


# --------------------------------------------------------------------- writing


def test_fader_and_mute_write_the_right_values(make_rig):
    rig = make_rig()
    assert rig.bank.set_param("channel", 9, "fader", -6.0) == (True, "")
    assert wait_for(lambda: rig.writes("/ch/09/mix/fader"))
    assert fader_to_db(rig.writes("/ch/09/mix/fader")[-1][1][0]) == pytest.approx(-6.0, abs=0.05)
    assert rig.bank.set_param("channel", 9, "mute", True)[0]
    assert wait_for(lambda: rig.sim.state["/ch/09/mix/on"] == 0)
    assert any("Muted channel 9 (Kick)" in e["text"] for e in rig.engine.snapshot()["events"])
    rig.bank.set_param("channel", 9, "mute", False)
    assert wait_for(lambda: rig.sim.state["/ch/09/mix/on"] == 1)


def test_channel_faders_can_never_be_pushed_past_the_ceiling(make_rig):
    rig = make_rig()
    rig.bank.set_param("channel", 1, "fader", 10.0)
    assert wait_for(lambda: rig.writes("/ch/01/mix/fader"))
    assert fader_to_db(rig.writes("/ch/01/mix/fader")[-1][1][0]) == pytest.approx(5.0, abs=0.05)


def test_eq_and_compressor_controls(make_rig):
    rig = make_rig()
    checks = [
        ("eq2_g", -4.5, "/ch/01/eq/2/g", lambda v: eq_gain_to_db(v) == pytest.approx(-4.5)),
        # Sent as the console's nearest frequency step (201 steps), within half a step.
        ("eq3_f", 3000, "/ch/01/eq/3/f", lambda v: 20 * 1000 ** v == pytest.approx(3000, rel=0.018)),
        ("dyn_thr", -24, "/ch/01/dyn/thr", lambda v: v == pytest.approx(0.6)),
        ("dyn_ratio", 7, "/ch/01/dyn/ratio", lambda v: v == 7 and isinstance(v, int)),
        ("dyn_on", False, "/ch/01/dyn/on", lambda v: v == 0),
        ("eq_on", False, "/ch/01/eq/on", lambda v: v == 0),
    ]
    for param, value, address, ok in checks:
        assert rig.bank.set_param("channel", 1, param, value) == (True, ""), param
        assert wait_for(lambda: rig.writes(address)), param
        assert ok(rig.writes(address)[-1][1][0]), param


def test_bad_requests_write_nothing(make_rig):
    rig = make_rig()
    bad = [("channel", 0, "fader", 0), ("channel", 33, "fader", 0), ("channel", True, "fader", 0),
           ("channel", "5", "fader", 0), ("channel", 5, "phantom", 1), ("channel", 5, "eq1_g", 99),
           ("channel", 5, "dyn_ratio", 50), ("main", None, "eq1_g", 0), ("main", None, "pan", 0),
           ("nonsense", 1, "fader", 0), ("channel", 5, "fader", "loud")]
    for target, n, param, value in bad:
        ok, message = rig.bank.set_param(target, n, param, value)
        assert not ok and message, (target, n, param, value)
    time.sleep(0.3)
    assert rig.sim.received == []


def test_hands_off_blocks_every_channel_write_including_gain(make_rig):
    rig = make_rig()
    rig.engine.set_hands_off(True)
    assert not rig.bank.set_param("channel", 1, "fader", 0)[0]
    assert not rig.bank.set_param("main", None, "mute", True)[0]
    assert not rig.bank.set_rta_source("ch:1")[0]
    assert not rig.bank.unlock_gain(True)[0]
    time.sleep(0.3)
    assert rig.sim.received == []


def test_nothing_is_written_when_the_console_cannot_be_reached():
    engine = Engine(Settings(x32_host="127.0.0.1"), SyntheticSource("balanced"), x32_port=9, simulated=True)
    engine.start()
    try:
        ok, message = engine.channels.set_param("channel", 1, "fader", 0)
        assert not ok and "reach" in message.lower()
        assert not engine.channels.nudge_gain(1, 1)[0]
    finally:
        engine.stop()


def test_moving_the_main_fader_here_pauses_automatic_changes(make_rig):
    rig = make_rig()
    assert rig.bank.set_param("main", None, "fader", -3.0)[0]
    plan = rig.engine.guard.plan("/main/st/eq/2/g", "eq", 0.0, -1.0,
                                 __import__("ai.safety", fromlist=["Origin"]).Origin.AUTO,
                                 rig.engine._clock())
    assert not plan.allowed and "by hand" in plan.reason
    # ...but moving a channel fader is ordinary mixing and does not
    assert rig.bank.set_param("channel", 1, "fader", -3.0)[0]


# --------------------------------------------------------------------- preamp gain


def test_gain_is_locked_until_unlocked(make_rig):
    rig = make_rig()
    ok, message = rig.bank.nudge_gain(5, 1.0)
    assert not ok and "locked" in message.lower()
    assert rig.writes("/headamp") == []


def test_gain_goes_to_the_right_preamp_and_is_confirmed(make_rig):
    rig = make_rig()
    assert rig.bank.unlock_gain(True)[0]
    assert rig.bank.nudge_gain(5, 1.0) == (True, "")
    assert wait_for(lambda: rig.writes("/headamp"))
    (address, (value,)), = rig.writes("/headamp")
    assert address == "/headamp/004/gain"  # channel 5 on a local input = preamp 4
    assert xc.float_to_lin(value, -12, 60) == pytest.approx(21.0)
    assert any("Raised the preamp gain for channel 5 (Acoustic) by 1 dB (now +21 dB, local input 5)" in e["text"]
               for e in rig.engine.snapshot()["events"])


def test_gain_follows_a_stage_box_on_aes50(make_rig):
    rig = make_rig(routing=(4, 5, 6, 7))  # AES50 port A for all four blocks
    rig.bank.unlock_gain(True)
    assert rig.bank.nudge_gain(5, -2.0)[0]
    assert wait_for(lambda: rig.writes("/headamp"))
    assert rig.writes("/headamp")[0][0] == "/headamp/036/gain"  # A5 = 32 + 4
    assert rig.bank.preamp_info(5)["label"] == "AES50 port A input 5"


def test_gain_is_refused_for_card_or_user_routing(make_rig):
    rig = make_rig(routing=(16, 1, 2, 3))
    rig.bank.unlock_gain(True)
    ok, message = rig.bank.nudge_gain(1, 1.0)
    assert not ok and "preamp" in message
    assert rig.bank.preamp_info(1)["available"] is False
    assert "card" in rig.bank.preamp_info(1)["reason"]
    assert rig.writes("/headamp") == []
    assert rig.bank.nudge_gain(9, 1.0)[0]  # channels on other blocks still work


def test_gain_steps_are_small_and_bounded(make_rig):
    rig = make_rig()
    rig.bank.unlock_gain(True)
    for bad in (0.1, 4.0, -5.0, 0.0, float("nan")):
        assert not rig.bank.nudge_gain(5, bad)[0]
    assert rig.writes("/headamp") == []
    for _ in range(4):  # 4 x 3 dB = 12 dB, the most it may move from where it started
        assert rig.bank.nudge_gain(5, 3.0)[0]
    ok, message = rig.bank.nudge_gain(5, 3.0)
    assert not ok and "Limit reached" in message
    final = xc.float_to_lin(rig.writes("/headamp")[-1][1][0], -12, 60)
    assert final == pytest.approx(32.0)  # started at +20
    # and the same limit holds downwards from the start
    rig.bank.nudge_gain(5, -3.0)
    for _ in range(8):
        rig.bank.nudge_gain(5, -3.0)
    assert xc.float_to_lin(rig.writes("/headamp")[-1][1][0], -12, 60) == pytest.approx(8.0)


def test_gain_relocks_after_the_timeout_and_on_request():
    now = [1000.0]
    rig = Rig(clock=lambda: now[0])
    try:
        rig.bank.unlock_gain(True)
        assert rig.bank.gain_unlocked(now[0])
        now[0] += 299
        assert rig.bank.gain_unlocked(now[0])
        now[0] += 2
        assert not rig.bank.gain_unlocked(now[0])
        assert "locked" in rig.bank.nudge_gain(5, 1.0)[1].lower()
        rig.bank.unlock_gain(True)
        rig.bank.unlock_gain(False)
        assert not rig.bank.gain_unlocked(now[0])
    finally:
        rig.close()


def test_phantom_power_is_never_written_to(make_rig):
    rig = make_rig()
    rig.bank.unlock_gain(True)
    for n in (1, 9, 32):
        rig.bank.nudge_gain(n, 1.0)
        rig.bank.set_param("channel", n, "phantom", 1)
    time.sleep(0.3)
    assert not any("phantom" in a for a, _ in rig.sim.received)


# --------------------------------------------------------------------- meters and spectrum


def test_live_meters_and_spectrum_arrive_in_the_right_units(make_rig):
    rig = make_rig()
    assert wait_for(lambda: rig.bank.live()["rta"] is not None and rig.bank.live()["inputs"][8] is not None)
    live = rig.bank.live()
    assert live["receiving"]
    assert len(live["inputs"]) == 32 and len(live["rta"]) == 100
    assert -60 < live["inputs"][0] < 0  # a named channel has a believable level in dBFS
    assert live["inputs"][25] == -90.0  # an unused channel is silent
    assert len(live["buses"]) == 16
    assert -60 < live["buses"][1] < 6  # DRUMS has channels sent to it
    assert live["buses"][5] == -90.0  # nothing is sent to bus 6
    assert live["main"][0] is not None and live["stream"] is not None
    assert all(-128 <= v <= 0 for v in live["rta"])


def test_raising_preamp_gain_raises_the_input_meter(make_rig):
    rig = make_rig()
    rig.bank.unlock_gain(True)
    assert wait_for(lambda: rig.bank.live()["inputs"][4] is not None)

    def averaged():
        samples = []
        for _ in range(12):
            samples.append(rig.bank.live()["inputs"][4])
            time.sleep(0.1)
        return sum(samples) / len(samples)

    before = averaged()
    for _ in range(2):
        assert rig.bank.nudge_gain(5, 3.0)[0]
    time.sleep(0.4)
    assert averaged() - before == pytest.approx(6.0, abs=1.5)


def test_compressor_gain_reduction_follows_the_threshold(make_rig):
    rig = make_rig()
    assert wait_for(lambda: rig.bank.live()["reduction"][0] is not None)
    rig.bank.set_param("channel", 1, "dyn_thr", -60)  # as low as it goes
    assert wait_for(lambda: (rig.bank.live()["reduction"][0] or 0) > 3)
    rig.bank.set_param("channel", 1, "dyn_on", False)
    assert wait_for(lambda: rig.bank.live()["reduction"][0] == 0.0)


def test_spectrum_source_can_be_changed_and_the_page_is_told(make_rig):
    rig = make_rig()
    assert wait_for(lambda: rig.bank.snapshot()["rta"]["source"] == 72)
    assert rig.bank.snapshot()["rta"]["label"] == "Main L/R"
    assert rig.bank.set_rta_source("ch:5")[0]
    assert wait_for(lambda: rig.sim.state["/-prefs/rta/source"] == 6)
    assert rig.bank.snapshot()["rta"]["label"] == "Channel 5"
    for bad in ("ch:0", "ch:33", "bus:17", "mtx:7", "bogus", "ch:"):
        assert not rig.bank.set_rta_source(bad)[0]


@pytest.mark.parametrize("forms,expected_form", [(("s",), 1), (("siii",), 2)])
def test_meter_feed_finds_the_request_form_the_console_accepts(forms, expected_form):
    from mixer.x32_client import X32Client

    sim = X32Simulator(meter_forms=forms).start()
    client = X32Client(sim.host, sim.port)
    feed = MeterFeed(client.send)
    client.on_meter = feed.on_meter
    try:
        assert client.connect(2)
        feed.start()
        assert wait_for(lambda: feed.frame(INPUTS) is not None, timeout=12)
        assert feed.form == expected_form and feed.form_confirmed
    finally:
        feed.stop()
        client.close()
        sim.stop()


def test_meter_data_is_never_mixed_into_settings(make_rig):
    rig = make_rig()
    assert wait_for(lambda: rig.bank.live()["rta"] is not None)
    assert rig.engine.client.cached("/meters/15") is None


def test_an_eq_change_here_holds_the_channel_and_its_partner_before_it_is_sent(make_rig):
    rig = make_rig()
    engine = rig.engine
    engine.channel_help.channels.update({7: "Keys L", 8: "Keys R"}, {7}, set())
    held = []
    original = engine.client.set

    def watching_set(address, value):
        if address.startswith("/ch/07/eq"):
            now = engine._clock()
            held.append([now < engine.guard._hold_until.get(scope, 0.0) for scope in ("ch/07", "ch/08")])
        original(address, value)

    engine.client.set = watching_set
    assert rig.bank.set_param("channel", 7, "eq2_g", -3.0) == (True, "")
    assert held == [[True, True]]


# ----------------------------------------------------------- checking changes


def test_a_refused_eq_change_is_reported(make_rig):
    rig = make_rig(ignore_writes=("/ch/05/eq",))
    assert rig.bank.set_param("channel", 5, "eq2_g", -3) == (True, "")
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    [entry] = rig.bank.refused()
    assert entry["address"] == "/ch/05/eq/2/g"
    assert entry["label"] == "Ch 5 EQ band 2 gain"
    assert entry["asked"] == "\u22123.0 dB" and entry["board"] == "0.0 dB"
    assert rig.bank.snapshot()["refused"] == [entry]
    text = ("The board didn't take a change to Ch 5 EQ band 2 gain "
            "(asked \u22123.0 dB, board has 0.0 dB).")
    assert wait_for(lambda: any(e["text"] == text and e["kind"] == "warning"
                                for e in list(rig.engine._events)), timeout=2.0)
    assert rig.bank.detail(5)["eq"]["bands"][1]["g"] == 0.0  # the board's real value


def test_an_accepted_change_is_not_reported(make_rig):
    rig = make_rig()
    assert rig.bank.set_param("channel", 5, "eq2_g", -3) == (True, "")
    time.sleep(1.5)
    assert rig.bank.refused() == []


def test_only_the_last_value_of_a_sweep_is_checked(make_rig):
    rig = make_rig()
    asked, real_get = [], rig.engine.client.get

    def spy(address, timeout=1.0):
        if address == "/ch/05/eq/2/g" and timeout == 0.6:  # the read-back
            asked.append(time.monotonic())
        return real_get(address, timeout)

    rig.engine.client.get = spy
    for i in range(20):
        assert rig.bank.set_param("channel", 5, "eq2_g", -10 + i * 7 / 19)[0]
        time.sleep(0.015)
    last_write = time.monotonic()
    time.sleep(1.5)
    assert rig.bank.refused() == []
    assert len(asked) == 1 and asked[0] > last_write


def test_a_person_on_the_board_wins(make_rig):
    rig = make_rig()
    assert rig.bank.set_param("channel", 5, "fader", -10)[0]
    assert wait_for(lambda: rig.writes("/ch/05/mix/fader"), timeout=2.0, step=0.01)
    rig.sim.set_local("/ch/05/mix/fader", db_to_fader(0.0))
    time.sleep(1.5)
    assert rig.bank.refused() == []


def test_no_answer_from_the_board_is_not_reported(make_rig):
    rig = make_rig(ignore_writes=("/ch/05/eq",))
    real_get = rig.engine.client.get
    rig.engine.client.get = lambda a, timeout=1.0: None if a == "/ch/05/eq/2/g" else real_get(a, timeout)
    assert rig.bank.set_param("channel", 5, "eq2_g", -3)[0]
    time.sleep(1.0)
    assert rig.bank.refused() == []


def test_refused_mutes_and_main_faders_are_reported_and_old_ones_leave_the_snapshot(make_rig):
    rig = make_rig(ignore_writes=("/ch/05/mix", "/main/st/mix"))
    assert rig.bank.set_param("channel", 5, "mute", True)[0]
    assert wait_for(lambda: len(rig.bank.refused()) == 1, timeout=2.0)
    assert rig.bank.set_param("main", None, "fader", -10)[0]
    assert wait_for(lambda: len(rig.bank.refused()) == 2, timeout=2.0)
    main, mute = rig.bank.refused()  # newest first
    assert (main["label"], main["asked"], main["board"]) == ("Main fader", "\u221210.0 dB", "0.0 dB")
    assert (mute["label"], mute["asked"], mute["board"]) == ("Ch 5 mute", "muted", "not muted")
    mute["time"] -= 61
    assert rig.bank.snapshot()["refused"] == [main]


def test_a_release_time_stored_as_the_boards_nearest_step_counts_as_taken():
    address = "/ch/05/dyn/release"
    sent = xc.encode("dyn_release", 137)[1]
    assert same_setting(address, sent, round(sent * 100) / 100)
    assert not same_setting(address, sent, sent + 0.02)
    assert not same_setting("/ch/05/mix/fader", 0.5, 0.503)
    assert not same_setting("/ch/05/dyn/ratio", 6, 5)


# ----------------------------------------------------------- buses, solo and sends


def events(rig):
    return [e["text"] for e in list(rig.engine._events)]


def stop_polling_mixes(rig):
    """A poll landing just after a write looks like the board pushing a newer value."""
    rig.engine._watch_addresses = lambda: []


def test_buses_overview(make_rig):
    rig = make_rig()
    buses = rig.bank.buses()
    assert [b["n"] for b in buses] == list(range(1, 17))
    assert set(buses[1]) == {"n", "name", "label", "color", "fader_db", "muted", "solo"}
    assert [b["label"] for b in buses[:4]] == ["TRACKS", "DRUMS", "VOCALS", "BAND"]
    assert buses[5]["name"] == "" and buses[5]["label"] == "Bus 6"
    assert all(b["color"] for b in buses[:4])
    assert buses[1]["fader_db"] == pytest.approx(0.0, abs=0.05)
    assert buses[1]["solo"] is False
    assert wait_for(lambda: rig.bank.overview()[31]["solo"] is False)


def test_bus_members_and_goes_to(make_rig):
    rig = make_rig()
    assert wait_for(lambda: len(rig.bank.bus_detail(2)["members"]) == 7)
    members = rig.bank.bus_detail(2)["members"]
    assert [m["n"] for m in members] == list(range(9, 16))
    assert [m["label"] for m in members] == ["Kick", "Snare", "Hi-hat", "Tom 1", "Tom 2", "OH L", "OH R"]
    assert wait_for(lambda: rig.bank.detail(3)["goes_to"] == [{"n": 3, "label": "VOCALS"}])
    detail = rig.bank.bus_detail(2)
    assert wait_for(lambda: rig.bank.bus_detail(2)["eq"]["bands"][5]["f"] is not None
                    and rig.bank.bus_detail(2)["dyn"]["on"] is not None)
    detail = rig.bank.bus_detail(2)
    assert detail["n"] == 2 and detail["eq"]["on"] is True and len(detail["eq"]["bands"]) == 6
    assert detail["eq"]["bands"][5]["type_name"] == "Parametric" and detail["dyn"]["on"] is False
    snap = rig.bank.snapshot(3, 2)
    assert len(snap["buses"]) == 16 and snap["bus_detail"]["n"] == 2
    assert rig.bank.snapshot()["bus_detail"] is None


def test_a_send_at_the_bottom_or_switched_off_does_not_feed_the_bus(make_rig):
    rig = make_rig()
    assert wait_for(lambda: len(rig.bank.bus_detail(2)["members"]) == 7)
    rig.sim.set_local("/ch/09/mix/02/level", 0.0)
    rig.sim.set_local("/ch/10/mix/02/on", 0)
    assert wait_for(lambda: [m["n"] for m in rig.bank.bus_detail(2)["members"]] == list(range(11, 16)))


def test_bus_fader_eq_and_solo_reach_the_board(make_rig):
    rig = make_rig()
    for target, n, param, value in (("bus", 2, "fader", -6), ("bus", 2, "eq5_g", -3),
                                    ("bus", 2, "solo", True), ("channel", 5, "solo", True)):
        assert rig.bank.set_param(target, n, param, value) == (True, ""), param
    assert wait_for(lambda: rig.sim.state["/-stat/solosw/05"] == 1
                    and rig.sim.state["/-stat/solosw/50"] == 1)
    assert wait_for(lambda: eq_gain_to_db(rig.sim.state["/bus/02/eq/5/g"]) == pytest.approx(-3.0))
    assert fader_to_db(rig.sim.state["/bus/02/mix/fader"]) == pytest.approx(-6.0, abs=0.05)
    assert rig.bank.buses()[1]["solo"] is True and rig.bank.overview()[4]["solo"] is True
    assert "Soloed bus 2 (DRUMS)." in events(rig) and "Soloed channel 5 (Acoustic)." in events(rig)
    assert rig.bank.set_param("bus", 2, "solo", False)[0]
    assert rig.bank.set_param("bus", 2, "mute", True)[0]
    assert wait_for(lambda: rig.sim.state["/-stat/solosw/50"] == 0 and rig.sim.state["/bus/02/mix/on"] == 0)
    assert "Solo off for bus 2 (DRUMS)." in events(rig) and "Muted bus 2 (DRUMS)." in events(rig)
    time.sleep(1.0)
    assert rig.bank.refused() == []


def test_bad_bus_and_solo_requests_write_nothing(make_rig):
    rig = make_rig()
    bad = [("bus", 0, "fader", 0), ("bus", 17, "fader", 0), ("bus", True, "fader", 0),
           ("bus", "2", "solo", True), ("bus", 2, "pan", 0), ("bus", 2, "eq7_g", 0),
           ("channel", 33, "solo", True), ("channel", 5, "eq5_g", 0), ("main", None, "solo", True),
           ("stream", None, "solo", True)]
    for target, n, param, value in bad:
        ok, message = rig.bank.set_param(target, n, param, value)
        assert not ok and message, (target, n, param, value)
    time.sleep(0.3)
    assert rig.sim.received == []


def test_bus_faders_can_never_be_pushed_past_the_ceiling(make_rig):
    rig = make_rig()
    assert rig.bank.set_param("bus", 1, "fader", 10.0)[0]
    assert wait_for(lambda: rig.writes("/bus/01/mix/fader"))
    assert fader_to_db(rig.writes("/bus/01/mix/fader")[-1][1][0]) == pytest.approx(5.0, abs=0.05)


def test_refused_bus_and_solo_changes_are_reported(make_rig):
    rig = make_rig(ignore_writes=("/bus/02", "/-stat/solosw"))
    assert rig.bank.set_param("bus", 2, "mute", True)[0]
    assert wait_for(lambda: len(rig.bank.refused()) == 1, timeout=2.0)
    assert rig.bank.set_param("channel", 5, "solo", True)[0]
    assert wait_for(lambda: len(rig.bank.refused()) == 2, timeout=2.0)
    solo, mute = rig.bank.refused()
    assert (mute["label"], mute["asked"], mute["board"]) == ("Bus 2 mute", "muted", "not muted")
    assert (solo["label"], solo["asked"], solo["board"]) == ("Ch 5 solo", "on", "off")


def test_bus_changes_refused_under_hands_off_and_offline(make_rig):
    changes = (("bus", 2, "fader", -6), ("bus", 2, "solo", True), ("channel", 5, "solo", True))
    rig = make_rig()
    rig.engine.set_hands_off(True)
    for change in changes:
        assert rig.bank.set_param(*change) == (False, "Hands off is on, so nothing will be changed.")
    time.sleep(1.0)
    assert rig.sim.received == [] and rig.bank.refused() == []
    engine = Engine(Settings(x32_host="127.0.0.1"), SyntheticSource("balanced"), x32_port=9, simulated=True)
    engine.start()
    try:
        for change in changes:
            assert engine.channels.set_param(*change) == (False, "Can't reach the console right now.")
        time.sleep(1.0)
        assert engine.channels.refused() == []
    finally:
        engine.stop()


def test_a_refused_main_fader_is_not_taken_for_a_hand_change(make_rig):
    rig = make_rig(ignore_writes=("/main/st/mix/fader",))
    stop_polling_mixes(rig)
    assert rig.bank.set_param("main", None, "fader", -10)[0]
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)
    assert any("didn't take a change to Main fader" in t for t in events(rig))
    assert not any("by hand" in t for t in events(rig))
    plan = rig.engine.guard.plan("/main/st/eq/2/g", "eq", 0.0, -1.0, Origin.AUTO, rig.engine._clock())
    assert plan.allowed, plan.reason


def test_a_refused_main_fader_sweep_does_not_leave_auto_held(make_rig):
    rig = make_rig(ignore_writes=("/main/st/mix/fader",))
    stop_polling_mixes(rig)
    for db in (-4, -7, -10):
        assert rig.bank.set_param("main", None, "fader", db)[0]
        time.sleep(0.05)
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)
    assert rig.engine.guard.plan("/main/st/eq/2/g", "eq", 0.0, -1.0, Origin.AUTO, rig.engine._clock()).allowed


def test_a_refused_main_fader_keeps_an_earlier_hand_hold(make_rig):
    now = [1000.0]
    rig = make_rig(clock=lambda: now[0], ignore_writes=("/main/st/mix/fader",))
    stop_polling_mixes(rig)
    rig.engine.guard.hold("main/st", now[0])  # someone adjusted the board a moment ago
    now[0] += 10
    assert rig.bank.set_param("main", None, "fader", -10)[0]
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    assert not rig.engine.guard.plan("/main/st/eq/2/g", "eq", 0.0, -1.0, Origin.AUTO, now[0]).allowed
    now[0] += 51  # the earlier hold ends on time
    assert rig.engine.guard.plan("/main/st/eq/2/g", "eq", 0.0, -1.0, Origin.AUTO, now[0]).allowed


@pytest.mark.parametrize("param,value", [("eq2_g", -3), ("eq2_f", 3000)])
def test_a_refused_channel_eq_change_is_not_taken_for_a_hand_change(make_rig, param, value):
    rig = make_rig(ignore_writes=("/ch/05/eq",))
    rig.bank.detail(5)
    assert wait_for(lambda: rig.bank.detail(5)["eq"]["bands"][1]["f"] is not None)
    announced = []
    real = rig.engine.channel_help.hand_change

    def spy(n, now, announce=False):
        if announce:
            announced.append(n)
        real(n, now, announce)

    rig.engine.channel_help.hand_change = spy
    assert rig.bank.set_param("channel", 5, param, value)[0]
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)
    assert announced == []


def test_assistant_never_writes_buses(tmp_path):
    rig = HelpRig(tmp_path / "channels.json", mode="auto")
    try:
        rig.band_at_125(9)
        rig.sim.channel_tone[9] = BOOMY
        rig.confirm({9: "kick"})
        time.sleep(10)
        assert wait_for(lambda: rig.writes("/ch/09/eq"), timeout=20)  # Auto really was acting
        assert [w for w in rig.writes() if w[0].startswith("/bus/")] == []
    finally:
        rig.close()


@pytest.mark.parametrize("target,n,param,asked,address,original,app_raw", [
    ("main", None, "fader", -10, "/main/st/mix/fader", 0.0, db_to_fader(-3.0)),
    ("channel", 5, "eq2_g", -8, "/ch/05/eq/2/g", 0.0, db_to_eq_gain(-3.0)),
    ("channel", 5, "eq2_f", 8000, "/ch/05/eq/2/f", None, xc.encode("eq2_f", 3000)[1]),
])
def test_a_refused_change_keeps_what_the_app_would_put_back(make_rig, target, n, param, asked,
                                                            address, original, app_raw):
    rig = make_rig(ignore_writes=(address,))
    stop_polling_mixes(rig)
    guard, now = rig.engine.guard, rig.engine._clock()
    before_raw = rig.sim.state[address]
    if original is None:  # a setting
        guard.commit_setting(address, before_raw, app_raw, now)
    else:  # the app moved it from 0 dB to -3 dB
        guard.commit(address, original, before_raw, -3.0, now)
    rig.sim.set_local(address, app_raw)
    assert wait_for(lambda: rig.engine._raw(address) == pytest.approx(app_raw, abs=1e-4))
    for value in (asked, asked):  # twice: a second write before the read-back, as in a sweep
        assert rig.bank.set_param(target, n, param, value)[0]
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)
    assert guard.baseline(address) == original
    assert guard.take_reverts() == [(address, pytest.approx(before_raw))]


@pytest.mark.parametrize("target,n,param,address,scope,to_raw,to_db", [
    ("main", None, "fader", "/main/st/mix/fader", "main/st", db_to_fader, fader_to_db),
    ("channel", 5, "eq2_g", "/ch/05/eq/2/g", "ch/05", db_to_eq_gain, eq_gain_to_db),
])
def test_a_sweep_the_board_partly_took_keeps_the_persons_value(make_rig, target, n, param, address,
                                                               scope, to_raw, to_db):
    rig = make_rig()
    stop_polling_mixes(rig)
    guard, now = rig.engine.guard, rig.engine._clock()
    app_raw = to_raw(-3.0)
    guard.commit(address, 0.0, rig.sim.state[address], -3.0, now)  # the app moved it 0 to -3 dB
    rig.sim.set_local(address, app_raw)
    assert wait_for(lambda: rig.engine._raw(address) == pytest.approx(app_raw, abs=1e-4))

    assert rig.bank.set_param(target, n, param, -5)[0]
    assert wait_for(lambda: to_db(rig.sim.state[address]) == pytest.approx(-5, abs=0.1), step=0.005)
    rig.sim.ignore_writes = (address,)  # the end of the drag is lost
    assert rig.bank.set_param(target, n, param, -10)[0]
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)

    assert rig.bank.refused()[0]["board"] == "\u22125.0 dB"
    assert guard.baseline(address) == pytest.approx(-5, abs=0.1)
    assert guard.held_until(scope) is not None
    assert not guard.plan(address, "fader" if target == "main" else "eq", -5.0, -1.0,
                          Origin.AUTO, rig.engine._clock()).allowed
    assert guard.take_reverts() == [(address, pytest.approx(to_raw(-5.0), abs=1e-3))]
    assert not any("by hand" in t for t in events(rig))


def test_a_write_that_fails_to_send_leaves_no_check_behind(make_rig):
    rig = make_rig()

    def broken(address, value):
        raise OSError("network down")

    rig.engine.client.set = broken
    with pytest.raises(OSError):
        rig.bank.set_param("channel", 5, "fader", -6)
    assert rig.bank._checks == {}


def test_the_poll_does_not_cancel_the_check_of_a_refused_main_fader(make_rig):
    rig = make_rig(ignore_writes=("/main/st/mix/fader",))
    assert wait_for(lambda: rig.engine._polled_once)
    assert rig.bank.set_param("main", None, "fader", -10)[0]
    assert rig.bank.checking("/main/st/mix/fader")
    rig.engine._refresh_console()  # a poll inside the read-back window
    assert wait_for(lambda: rig.bank.refused(), timeout=2.0)
    time.sleep(0.5)
    assert any("didn't take a change to Main fader" in t for t in events(rig))
    assert not any("by hand" in t for t in events(rig))
    assert not rig.bank.checking("/main/st/mix/fader")
