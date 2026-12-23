import threading
import time

import pytest

from mixer.x32_channels import lowcut_to_float
from mixer.x32_client import X32Client
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import (
    db_to_eq_gain,
    db_to_fader,
    eq_freq_to_hz,
    eq_gain_to_db,
    fader_to_db,
    main_target,
    stream_target,
)


# --------------------------------------------------------------------- values


def test_fader_known_points():
    assert fader_to_db(0.75) == pytest.approx(0.0)
    assert fader_to_db(1.0) == pytest.approx(10.0)
    assert fader_to_db(0.5) == pytest.approx(-10.0)
    assert fader_to_db(0.25) == pytest.approx(-30.0)
    assert fader_to_db(0.0625) == pytest.approx(-60.0)
    assert fader_to_db(0.0) == pytest.approx(-90.0)


@pytest.mark.parametrize("db", [-90, -75, -60, -45, -30, -20, -10, -3, 0, 4, 10])
def test_fader_round_trip(db):
    assert fader_to_db(db_to_fader(db)) == pytest.approx(db)


def test_fader_clamps_out_of_range():
    assert db_to_fader(40) == pytest.approx(1.0)
    assert db_to_fader(-200) == pytest.approx(0.0)


def test_eq_conversions():
    assert eq_gain_to_db(0.5) == pytest.approx(0.0)
    assert eq_gain_to_db(1.0) == pytest.approx(15.0)
    assert db_to_eq_gain(-15) == pytest.approx(0.0)
    assert eq_freq_to_hz(0.0) == pytest.approx(20.0)
    assert eq_freq_to_hz(1.0) == pytest.approx(20000.0)


def test_targets():
    assert main_target().fader == "/main/st/mix/fader"
    assert stream_target(2).fader == "/mtx/02/mix/fader"
    with pytest.raises(ValueError):
        stream_target(7)


# --------------------------------------------------------------------- client


@pytest.fixture
def console():
    sim = X32Simulator().start()
    yield sim
    sim.stop()


@pytest.fixture
def client(console):
    changes = []
    c = X32Client(console.host, console.port, on_change=lambda a, p: changes.append((a, p)))
    c.changes = changes
    assert c.connect(timeout=2.0)
    yield c
    c.close()


def test_connect_reads_info(client):
    assert client.info["model"] == "X32C"
    assert client.online


def test_get_and_set_round_trip(client, console):
    assert client.get_float("/main/st/mix/fader") == pytest.approx(0.75)
    client.set("/main/st/mix/fader", 0.6)
    deadline = time.time() + 2
    while time.time() < deadline and console.state["/main/st/mix/fader"] != pytest.approx(0.6):
        time.sleep(0.02)
    assert console.state["/main/st/mix/fader"] == pytest.approx(0.6)
    assert client.get_float("/main/st/mix/fader") == pytest.approx(0.6)


def test_simulator_has_lowcut_and_links(client):
    assert client.get("/ch/05/preamp/hpon") == (0,)
    assert client.get_float("/ch/05/preamp/hpf") == pytest.approx(lowcut_to_float(80))
    assert client.get("/config/chlink/7-8") == (1,)  # Keys L/R
    assert client.get("/config/chlink/1-2") == (0,)


def test_unknown_address_times_out(client):
    assert client.get("/nonsense/path", timeout=0.3) is None


def test_changes_from_other_devices_arrive(client, console):
    time.sleep(0.2)  # let /xremote register
    console.set_local("/mtx/01/mix/fader", 0.5)
    deadline = time.time() + 2
    while time.time() < deadline and not client.changes:
        time.sleep(0.02)
    assert client.changes[0][0] == "/mtx/01/mix/fader"
    assert client.changes[0][1][0] == pytest.approx(0.5)


def test_no_console_means_connect_fails_but_does_not_raise():
    c = X32Client("127.0.0.1", 9)  # nothing listens here
    try:
        assert c.connect(timeout=0.3) is False
        assert not c.online
    finally:
        c.close()


def test_a_late_connect_after_close_starts_nothing(console):
    c = X32Client(console.host, console.port)
    c.close()
    before = threading.active_count()
    assert c.connect(timeout=0.3) is False
    assert c._threads == [] and c._sock is None
    assert threading.active_count() == before


def test_sending_after_close_is_a_clear_error(client):
    client.close()
    with pytest.raises(RuntimeError, match="closed"):
        client.send("/xremote")
    with pytest.raises(RuntimeError, match="closed"):
        client.set("/main/st/mix/fader", 0.5)


def test_close_wakes_a_waiting_read(client, console):
    started = time.monotonic()
    threading.Timer(0.2, client.close).start()
    assert client.get("/nonsense/path", timeout=3.0) is None
    assert time.monotonic() - started < 1.5
