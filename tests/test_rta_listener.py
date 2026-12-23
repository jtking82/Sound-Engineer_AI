import time

import pytest

from app.channel_bank import RTA_POSITION, RTA_SOURCE
from app.rta_listener import RtaListener
from mixer import x32_meters as xm
from mixer.x32_client import X32Client
from mixer.x32_simulator import X32Simulator, channel_eq_response_db, default_state
from mixer.x32_values import db_to_eq_gain, hz_to_eq_freq


class Link:
    """The real client, with a switch that makes the console look unreachable."""

    def __init__(self, client):
        self.client = client
        self.down = False

    @property
    def online(self):
        return not self.down and self.client.online

    def set(self, address, value):
        if not self.down:  # nothing gets through a dead network
            self.client.set(address, value)

    def __getattr__(self, name):
        return getattr(self.client, name)


@pytest.fixture
def rig():
    sim = X32Simulator().start()
    feed = None
    listener = None

    def changed(address, params):
        if address in (RTA_SOURCE, RTA_POSITION) and params:
            listener.console_reported(address, int(params[0]), time.monotonic())

    client = X32Client(sim.host, sim.port, on_change=changed,
                       on_meter=lambda a, b: feed.on_meter(a, b))
    feed = xm.MeterFeed(client.send)
    link = Link(client)
    listener = RtaListener(lambda: link, lambda: feed,
                           settle_s=0.3, dwell_s=0.6, resume_after_s=2)
    listener.link = link
    assert client.connect()
    feed.start()
    yield sim, client, listener
    feed.stop()
    client.close()
    sim.stop()


def run_until(listener, channels, done, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = listener.tick(time.monotonic(), channels)
        if done(result):
            return result
        time.sleep(0.05)
    raise AssertionError("condition not reached")


def wait_for(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def status(listener):
    return listener.state(time.monotonic())


def borrow(listener, n):
    """Tick until channel n is being listened to and the console has been told."""
    run_until(listener, [n], lambda r: status(listener)["channel"] == n)
    assert listener.link.get(RTA_SOURCE) == (1 + n,)


def console(sim):
    return sim.state[RTA_SOURCE], sim.state[RTA_POSITION]


def shows(sim, source, pos):
    return wait_for(lambda: console(sim) == (source, pos))


def test_visits_channels_and_restores(rig):
    sim, client, lst = rig
    sim.state[RTA_SOURCE] = 72
    sim.state[RTA_POSITION] = 0
    n, reading = run_until(lst, [5, 9], lambda r: r and r[0] == 5)
    assert len(reading) == 8
    run_until(lst, [5, 9], lambda r: r and r[0] == 9)
    # The listener has already moved on to channel 5 again.
    assert shows(sim, 6, 1)
    lst.release()
    assert shows(sim, 72, 0)
    assert status(lst) == {"listening": False, "channel": None, "paused": None,
                           "resume_in_s": None}


def test_no_channels_releases(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    assert lst.tick(time.monotonic(), []) is None
    assert shows(sim, 72, 1)


def test_reading_follows_the_channel_tone(rig):
    sim, client, lst = rig
    sim.channel_tone[9] = {125: 10.0}
    n, reading = run_until(lst, [9], lambda r: r is not None)
    assert n == 9
    assert reading[1] - reading[3] > 6


def test_eq_cut_shows_up_in_the_reading(rig):
    sim, client, lst = rig
    sim._channel_amplitude = lambda n, state, t: 0.05  # hold the level still
    sim.channel_tone[9] = {125: 10.0}
    _, before = run_until(lst, [9], lambda r: r is not None)
    sim.state["/ch/09/eq/1/type"] = 2
    sim.state["/ch/09/eq/1/f"] = hz_to_eq_freq(125)
    sim.state["/ch/09/eq/1/g"] = db_to_eq_gain(-8.0)
    sim.state["/ch/09/eq/1/q"] = 0.6  # about 1.4
    _, after = run_until(lst, [9], lambda r: r is not None)
    assert before[1] - after[1] > 4


def test_silent_channel_reads_very_low(rig):
    sim, client, lst = rig
    _, reading = run_until(lst, [25], lambda r: r is not None)
    assert max(reading) < -70


def test_eq_response_shapes():
    state = default_state()
    base = "/ch/01"
    state[f"{base}/eq/1/type"] = 1  # low shelf at 100 Hz
    state[f"{base}/eq/1/g"] = db_to_eq_gain(6.0)
    state[f"{base}/eq/4/g"] = db_to_eq_gain(-6.0)  # high shelf at 8 kHz
    assert channel_eq_response_db(state, 1, 30) == pytest.approx(6.0, abs=0.3)
    assert channel_eq_response_db(state, 1, 16000) == pytest.approx(-6.0, abs=0.3)
    state[f"{base}/eq/on"] = 0
    assert channel_eq_response_db(state, 1, 30) == 0.0
    state[f"{base}/preamp/hpon"] = 1  # low cut at 80 Hz, separate from the EQ switch
    assert channel_eq_response_db(state, 1, 40) == pytest.approx(-12.0, abs=0.1)
    assert channel_eq_response_db(state, 1, 160) == 0.0


def test_person_on_console_wins(rig):  # Review Focus 1
    sim, client, lst = rig
    borrow(lst, 5)
    sim.set_local(RTA_SOURCE, 72)  # someone presses RTA: Main on the desk
    assert wait_for(lambda: status(lst)["paused"] == "spectrum")
    assert status(lst)["resume_in_s"] in (1, 2)
    assert lst.tick(time.monotonic(), [5]) is None
    lst.release()
    assert sim.state[RTA_SOURCE] == 72  # not "restored" over the person


def test_resumes_after_the_hold_and_saves_the_new_setting(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    sim.set_local(RTA_SOURCE, 50)
    assert wait_for(lambda: status(lst)["paused"] == "spectrum")
    borrow(lst, 5)
    lst.release()
    assert shows(sim, 50, 1)


def test_position_change_does_not_leave_the_borrowed_channel_behind(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    sim.set_local(RTA_POSITION, 0)  # only pre/post: the source is still ours
    assert wait_for(lambda: status(lst)["paused"] == "spectrum")
    borrow(lst, 5)
    lst.release()
    assert shows(sim, 72, 0)


def visit_5_then_9(sim, lst):
    """Borrow channel 5 then 9, then leave the console on 5 as if the move was lost."""
    borrow(lst, 5)
    run_until(lst, [5, 9], lambda r: status(lst)["channel"] == 9)
    assert lst.link.get(RTA_SOURCE) == (10,)
    sim.state[RTA_SOURCE] = 6  # no push


def test_report_of_an_earlier_borrowed_channel_is_not_saved_as_the_setting(rig):
    sim, client, lst = rig
    visit_5_then_9(sim, lst)
    lst.console_reported(RTA_SOURCE, 6, time.monotonic())  # e.g. the Mixer page's poll
    run_until(lst, [9], lambda r: r is not None)  # a whole visit, after any hold
    lst.release()
    assert shows(sim, 72, 1)


def test_an_earlier_borrowed_channel_picked_on_the_console_pauses(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    run_until(lst, [5, 9], lambda r: status(lst)["channel"] == 9)
    assert lst.link.get(RTA_SOURCE) == (10,)
    sim.set_local(RTA_SOURCE, 6)  # someone picks channel 5 on the desk
    assert wait_for(lambda: status(lst)["paused"] == "spectrum")
    assert lst.tick(time.monotonic(), [5, 9]) is None
    assert sim.state[RTA_SOURCE] == 6


def test_person_used_rta_mid_borrow_remembers_the_borrowed_channels(rig):
    sim, client, lst = rig
    visit_5_then_9(sim, lst)
    sim.state[RTA_POSITION] = 0  # only pre/post chosen on the Mixer page
    lst.person_used_rta(time.monotonic())
    lst.person_used_rta(time.monotonic())  # a second choice must not forget it either
    borrow(lst, 9)
    lst.release()
    assert shows(sim, 72, 0)


def test_pause_button_restores(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    lst.pause(True)
    assert shows(sim, 72, 1)
    assert status(lst)["paused"] == "button"
    assert lst.tick(time.monotonic(), [5]) is None
    assert console(sim) == (72, 1)
    lst.pause(False)
    borrow(lst, 5)


def test_hands_off_restores_at_once(rig):  # Review Focus 5
    sim, client, lst = rig
    borrow(lst, 5)
    lst.hands_off(True)
    assert shows(sim, 72, 1)
    assert client.get("/info") is not None  # both restore writes have landed
    writes = len(sim.received)
    lst.pause(True)
    lst.person_used_rta(time.monotonic())
    assert status(lst)["paused"] == "hands_off"
    assert lst.tick(time.monotonic(), [5]) is None
    lst.release()
    assert len(sim.received) == writes
    lst.hands_off(False)
    assert status(lst)["paused"] == "button"
    lst.pause(False)
    assert status(lst)["paused"] == "spectrum"


def drop(lst):
    lst.link.down = True
    assert lst.tick(time.monotonic(), [5]) is None
    assert status(lst)["paused"] == "offline"
    assert not status(lst)["listening"]


def test_reconnect_keeps_the_saved_setting(rig):  # Review Focus 2, case A
    sim, client, lst = rig
    borrow(lst, 5)
    drop(lst)
    lst.link.down = False
    lst.release()
    assert shows(sim, 72, 1)


def test_reconnect_resaves_a_changed_setting(rig):  # Review Focus 2, case B
    sim, client, lst = rig
    borrow(lst, 5)
    drop(lst)
    sim.state[RTA_SOURCE] = 40
    lst.link.down = False
    borrow(lst, 5)  # carries straight on; this is not a "person" pause
    assert status(lst)["paused"] is None
    lst.release()
    assert shows(sim, 40, 1)


def test_release_after_reconnect_leaves_a_changed_setting(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    drop(lst)
    sim.state[RTA_SOURCE] = 40
    lst.link.down = False
    lst.release()
    assert client.get("/info") is not None
    assert sim.state[RTA_SOURCE] == 40


def test_writes_lost_before_the_drop_was_noticed(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    run_until(lst, [5, 9], lambda r: status(lst)["channel"] == 9)
    assert shows(sim, 10, 1)
    drop(lst)
    sim.state[RTA_SOURCE] = 6  # the move to channel 9 never arrived
    lst.link.down = False
    borrow(lst, 9)
    lst.release()
    assert shows(sim, 72, 1)


def test_released_while_offline_is_not_saved_as_the_setting(rig):
    sim, client, lst = rig
    borrow(lst, 5)
    drop(lst)
    lst.pause(True)  # cannot be restored now
    lst.pause(False)
    lst.link.down = False
    borrow(lst, 5)
    lst.release()
    assert shows(sim, 72, 1)


def release_offline(lst, how=lambda lst: lst.release()):
    borrow(lst, 5)
    lst.link.down = True
    how(lst)
    lst.link.down = False


@pytest.mark.parametrize("how", [
    lambda lst: lst.release(),
    lambda lst: lst.pause(True),
    lambda lst: lst.hands_off(True),
], ids=["release", "pause", "hands_off"])
def test_restore_waits_for_the_console_to_come_back(rig, how):
    sim, client, lst = rig
    release_offline(lst, how)
    assert sim.state[RTA_SOURCE] == 6
    assert lst.tick(time.monotonic(), [5]) is None
    assert shows(sim, 72, 1)
    assert client.get("/info") is not None  # both restore writes have landed
    writes = len(sim.received)
    lst.release()
    assert client.get("/info") is not None
    assert len(sim.received) == writes  # nothing left pending


@pytest.mark.parametrize("how", [
    lambda sim, lst: lst.person_used_rta(time.monotonic()),
    lambda sim, lst: sim.set_local(RTA_SOURCE, 50),
], ids=["mixer_page", "console"])
def test_a_person_cancels_the_pending_restore(rig, how):
    sim, client, lst = rig
    release_offline(lst)
    how(sim, lst)
    assert wait_for(lambda: status(lst)["paused"] == "spectrum")
    before = console(sim)
    assert lst.tick(time.monotonic(), [5]) is None
    assert client.get("/info") is not None
    assert console(sim) == before


def test_pending_restore_leaves_a_setting_changed_while_offline(rig):
    sim, client, lst = rig
    release_offline(lst)
    sim.state[RTA_SOURCE] = 40
    assert lst.tick(time.monotonic(), [5]) is None
    assert status(lst)["paused"] is None  # not mistaken for a person just now
    assert console(sim) == (40, 1)


def test_borrows_nothing_if_the_setting_cannot_be_read(rig):
    sim, client, lst = rig
    del sim.state[RTA_POSITION]  # the console never answers for it
    assert lst.tick(time.monotonic(), [5]) is None
    assert not status(lst)["listening"]
    assert not [a for a, _ in sim.received if a.startswith("/-prefs/rta")]


def test_network_errors_do_not_escape(rig):
    sim, client, lst = rig
    borrow(lst, 5)

    def broken(*args):
        raise OSError("network down")

    lst.link.set = broken
    lst.tick(time.monotonic(), [9])
    lst.release()
