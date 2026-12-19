import pytest

from mixer import scales
from mixer.targets import main_target, stream_target
from mixer.x32 import X32Error

from .conftest import wait_for


def test_info_and_connection(client):
    assert client.check_connection()
    assert client.console_info[2] == "X32C"
    assert client.connected


def test_read_main_fader(client):
    assert scales.fader_to_db(client.get("/main/st/mix/fader")) == pytest.approx(0.0, abs=0.1)


def test_change_reaches_console(client, console):
    client.set("/mtx/01/mix/fader", scales.db_to_fader(-6.0))
    assert wait_for(lambda: console.value("/mtx/01/mix/fader") == pytest.approx(scales.db_to_fader(-6.0)))
    assert client.cached("/mtx/01/mix/fader") == pytest.approx(scales.db_to_fader(-6.0))


def test_change_from_ipad_shows_up_in_our_app(client, ipad, console):
    seen = []
    client.add_listener(lambda address, args: seen.append((address, args)))
    assert wait_for(lambda: len([m for m in console.received if m.address == "/xremote"]) >= 2)

    ipad.set("/main/st/eq/2/g", scales.db_to_eq_gain(-3.0))
    assert wait_for(lambda: client.cached("/main/st/eq/2/g") == pytest.approx(scales.db_to_eq_gain(-3.0)))
    assert seen and seen[-1][0] == "/main/st/eq/2/g"


def test_our_change_shows_up_on_ipad(client, ipad, console):
    assert wait_for(lambda: len([m for m in console.received if m.address == "/xremote"]) >= 2)
    client.set("/main/st/mix/fader", scales.db_to_fader(-2.0))
    assert wait_for(lambda: ipad.cached("/main/st/mix/fader") == pytest.approx(scales.db_to_fader(-2.0)))


def test_console_surface_change_is_pushed(client, console):
    console.surface_change("/main/st/mix/on", 0)
    assert wait_for(lambda: client.cached("/main/st/mix/on") == 0)


def test_query_replies_are_not_reported_as_changes(client):
    seen = []
    client.add_listener(lambda address, args: seen.append(address))
    client.get("/main/st/mix/fader")
    assert seen == []


def test_unknown_address_times_out(client):
    with pytest.raises(X32Error):
        client.query("/not/a/real/address", timeout=0.2)


def test_no_console_means_not_connected():
    from mixer.x32 import X32Client
    with X32Client("127.0.0.1", 9) as lonely:  # nothing listens on port 9
        assert not lonely.check_connection(timeout=0.2)
        assert not lonely.connected


def test_targets():
    assert main_target().fader == "/main/st/mix/fader"
    assert stream_target(3).eq(2, "g") == "/mtx/03/eq/2/g"
    with pytest.raises(ValueError):
        stream_target(7)
    with pytest.raises(ValueError):
        main_target().eq(7, "g")


def test_stays_connected_while_nothing_changes(console, monkeypatch):
    """The X32 never answers /xremote, so a quiet console must still count as connected."""
    import mixer.x32 as x32
    monkeypatch.setattr(x32, "XREMOTE_INTERVAL_S", 0.2)
    monkeypatch.setattr(x32, "CONNECTION_TIMEOUT_S", 0.5)
    with x32.X32Client(console.host, console.port) as quiet:
        seen = []
        quiet.add_listener(lambda address, args: seen.append(address))
        import time
        time.sleep(1.5)
        assert quiet.connected
        assert seen == []  # keep-alive replies are not reported as changes
