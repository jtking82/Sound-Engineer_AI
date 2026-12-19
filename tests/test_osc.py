import pytest

from mixer import osc


def test_round_trip_all_types():
    data = osc.encode("/main/st/mix/fader", 0.75, 3, "hello", b"\x01\x02\x03")
    assert len(data) % 4 == 0
    message = osc.decode(data)
    assert message.address == "/main/st/mix/fader"
    assert message.args[0] == pytest.approx(0.75)
    assert message.args[1:] == (3, "hello", b"\x01\x02\x03")


def test_query_has_no_arguments():
    assert osc.decode(osc.encode("/info")) == osc.OscMessage("/info")


def test_known_bytes():
    # "/xremote" is 8 chars, so it pads to 12 bytes, then ",\0\0\0".
    assert osc.encode("/xremote") == b"/xremote\x00\x00\x00\x00,\x00\x00\x00"


@pytest.mark.parametrize("bad", [b"", b"hello", b"/abc\x00\x00\x00\x00,f\x00\x00\x00"])
def test_rejects_bad_packets(bad):
    with pytest.raises(osc.OscError):
        osc.decode(bad)


def test_rejects_unsupported_types():
    with pytest.raises(osc.OscError):
        osc.encode("/x", True)
    with pytest.raises(osc.OscError):
        osc.encode("no-slash")
