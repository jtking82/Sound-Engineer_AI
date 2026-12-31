import math

import pytest

from mixer import x32_channels as c
from mixer.x32_values import eq_gain_to_db


# --------------------------------------------------------------------- preamp mapping


def routing(*values):
    return {i: v for i, v in enumerate(values)}


def test_local_inputs_map_straight_to_the_matching_preamp():
    r = routing(0, 1, 2, 3)  # AN1-8, AN9-16, AN17-24, AN25-32 (the console's default)
    for source in range(1, 33):
        route = c.preamp_route(source, r)
        assert route.index == source - 1
        assert "local input" in route.label
    assert c.preamp_route(5, r).gain_address == "/headamp/004/gain"


def test_stage_box_on_aes50_a_maps_to_headamp_32_and_up():
    r = routing(4, 5, 6, 7)  # A1-8, A9-16, A17-24, A25-32
    assert c.preamp_route(1, r).index == 32
    assert c.preamp_route(1, r).label == "AES50 port A input 1"
    assert c.preamp_route(16, r).index == 32 + 15
    assert c.preamp_route(32, r).index == 32 + 31


def test_other_blocks_of_the_stage_box_and_port_b():
    # channels 1-8 take A33-40, channels 9-16 take B1-8
    r = routing(8, 10, 0, 0)
    assert c.preamp_route(1, r).index == 32 + 32
    assert c.preamp_route(9, r).index == 80
    assert c.preamp_route(9, r).label == "AES50 port B input 1"
    r = routing(9, 15, 0, 0)  # A41-48, B41-48
    assert c.preamp_route(8, r).index == 32 + 47 == 79  # last AES50-A preamp
    assert c.preamp_route(16, r).index == 80 + 47 == 127  # last AES50-B preamp


def test_mixed_routing_is_resolved_per_block():
    r = routing(0, 4, 10, 1)
    assert c.preamp_route(3, r).index == 2  # local 3
    assert c.preamp_route(10, r).index == 32 + 1  # A2
    assert c.preamp_route(17, r).index == 80  # B1
    assert c.preamp_route(25, r).index == 8  # AN9-16, first of the block


@pytest.mark.parametrize("value", [16, 17, 19, 20, 23, 99, -1])
def test_card_and_user_routing_never_offer_preamp_gain(value):
    assert c.preamp_route(1, routing(value, 0, 0, 0)) is None


@pytest.mark.parametrize("source", [None, 0, 33, 40, 64])
def test_channels_not_fed_by_a_logical_input_have_no_preamp(source):
    assert c.preamp_route(source, routing(0, 1, 2, 3)) is None


def test_unknown_routing_means_no_preamp():
    assert c.preamp_route(1, {}) is None
    assert c.preamp_route(9, {0: 0}) is None  # block 1 unknown


def test_every_preamp_index_is_in_range_and_unique_for_every_valid_routing():
    seen = set()
    for value in range(16):
        route = c.preamp_route(1, routing(value, 0, 0, 0))
        assert 0 <= route.index <= 127
        seen.add(route.index)
    assert len(seen) == 16


# --------------------------------------------------------------------- conversions


def test_linear_and_log_round_trips():
    for x in (-100, -37.5, 0, 55, 100):
        assert c.float_to_lin(c.lin_to_float(x, -100, 100), -100, 100) == pytest.approx(x)
    for x in (5, 40, 300, 4000):
        assert c.float_to_log(c.log_to_float(x, 5, 4000), 5, 4000) == pytest.approx(x)
    assert c.float_to_log(0.0, 10.0, 0.3) == pytest.approx(10.0)  # Q runs "backwards"
    assert c.float_to_log(1.0, 10.0, 0.3) == pytest.approx(0.3)


def test_encode_fader_mute_pan():
    address, value = c.encode("fader", 0.0)
    assert address == "/mix/fader" and value == pytest.approx(0.75)
    assert c.encode("fader", 99)[1] == pytest.approx(c.encode("fader", 5.0)[1])  # capped at the ceiling
    assert c.encode("fader", -500)[1] == pytest.approx(0.0)
    assert c.encode("mute", True) == ("/mix/on", 0)  # muted means "on" is off
    assert c.encode("mute", False) == ("/mix/on", 1)
    assert c.encode("pan", -100)[1] == pytest.approx(0.0)
    assert c.encode("pan", 0)[1] == pytest.approx(0.5)
    assert c.encode("pan", 100)[1] == pytest.approx(1.0)


def test_encode_eq():
    assert c.encode("eq2_g", 0) == ("/eq/2/g", pytest.approx(0.5))
    assert eq_gain_to_db(c.encode("eq4_g", -6.0)[1]) == pytest.approx(-6.0)
    assert c.encode("eq1_f", 20)[1] == pytest.approx(0.0)
    assert c.encode("eq1_f", 20000)[1] == pytest.approx(1.0)
    assert c.encode("eq3_q", 10)[1] == pytest.approx(0.0)
    assert c.encode("eq3_q", 0.3)[1] == pytest.approx(1.0)
    assert c.encode("eq_on", True) == ("/eq/on", 1)


def test_encode_compressor():
    assert c.encode("dyn_thr", -60)[1] == pytest.approx(0.0)
    assert c.encode("dyn_thr", 0)[1] == pytest.approx(1.0)
    assert c.encode("dyn_ratio", 6) == ("/dyn/ratio", 6) and isinstance(c.encode("dyn_ratio", 6)[1], int)
    assert c.RATIOS[6] == 4.0
    assert c.encode("dyn_mgain", 24)[1] == pytest.approx(1.0)
    assert c.encode("dyn_attack", 60)[1] == pytest.approx(0.5)
    assert c.encode("dyn_release", 5)[1] == pytest.approx(0.0)
    assert c.encode("dyn_release", 4000)[1] == pytest.approx(1.0)
    assert c.encode("dyn_on", False) == ("/dyn/on", 0)


@pytest.mark.parametrize("param,value", [
    ("eq5_g", 0), ("eq0_f", 100), ("eq1_x", 1), ("bogus", 1), ("dyn_ratio", 12), ("dyn_ratio", -1),
    ("eq1_g", 16), ("eq1_g", "loud"), ("eq1_f", 5), ("eq1_q", 0.1), ("dyn_thr", 3),
    ("pan", 101), ("fader", float("nan")), ("fader", None), ("dyn_attack", float("inf")),
    ("fader", True),
])
def test_invalid_requests_are_refused(param, value):
    with pytest.raises(c.ParamError):
        c.encode(param, value)


def test_decode_helpers_read_friendly_values():
    raw = {
        "/ch/01/eq/1/f": c.hz_to_eq_freq(250), "/ch/01/eq/1/g": 0.4, "/ch/01/eq/1/q": 0.5,
        "/ch/01/eq/1/type": 2,
        "/ch/01/dyn/on": 1, "/ch/01/dyn/thr": 0.5, "/ch/01/dyn/ratio": 6, "/ch/01/dyn/knee": 0.4,
        "/ch/01/dyn/mgain": 0.25, "/ch/01/dyn/attack": 0.1, "/ch/01/dyn/release": 0.5,
    }
    band = c.decode_eq_band(raw.get, "/ch/01", 1)
    assert band["f"] == pytest.approx(250, abs=0.2) and band["g"] == pytest.approx(-3.0)
    assert band["q"] == pytest.approx(10 * (0.3 / 10) ** 0.5, abs=0.01)
    assert band["type_name"] == "Parametric"
    dyn = c.decode_dynamics(raw.get, "/ch/01")
    assert dyn == {"on": True, "thr": -30.0, "ratio_index": 6, "ratio": 4.0, "knee": 2.0,
                   "mgain": 6.0, "attack": 12, "release": pytest.approx(round(5 * 800 ** 0.5))}


def test_decode_with_missing_values_gives_none_not_errors():
    band = c.decode_eq_band(lambda a: None, "/ch/01", 1)
    assert band["f"] is None and band["g"] is None and band["type_name"] is None
    assert c.decode_dynamics(lambda a: None, "/ch/01")["ratio"] is None


# --------------------------------------------------------------------- band type, low cut, playback


def test_lowcut_scale_round_trips_and_hits_the_ends():
    assert c.lowcut_to_float(20) == pytest.approx(0.0)
    assert c.lowcut_to_float(400) == pytest.approx(1.0)
    assert c.float_to_lowcut(c.lowcut_to_float(100)) == pytest.approx(100, rel=1e-6)


def test_playback_comes_from_card_routing_only():
    r = {0: 0, 1: 1, 2: 18, 3: 3}  # In17-24 from the card
    assert c.is_playback(18, r)
    assert not c.is_playback(5, r)
    assert not c.is_playback(None, r)
    assert not c.is_playback(18, {0: 0, 1: 1})  # routing unknown: not playback


def test_encode_setting_type_and_lowcut():
    assert c.encode_setting("eq2_type", 2) == ("/eq/2/type", 2)
    assert c.encode_setting("lowcut_on", True) == ("/preamp/hpon", 1)
    tail, v = c.encode_setting("lowcut_hz", 100)
    assert tail == "/preamp/hpf" and v == pytest.approx(0.54)  # the console step nearest 100 Hz


def test_frequencies_and_q_are_sent_in_the_consoles_steps():
    for param, value, steps in (("eq1_f", 250, 200), ("eq3_f", 3000, 200), ("eq2_q", 2.0, 71)):
        v = c.encode(param, value)[1]
        assert v * steps == pytest.approx(round(v * steps), abs=1e-9), param
    assert c.encode("eq1_f", 250)[1] == pytest.approx(0.365)
    assert c.encode_setting("lowcut_hz", 80)[1] * 100 == pytest.approx(round(c.lowcut_to_float(80) * 100))
    # What a console returns for one of its own steps names that step by its roundest value.
    assert c.round_eq_hz(c.eq_freq_to_hz(c.encode("eq1_f", 250)[1])) == 250
    assert c.round_eq_hz(c.eq_freq_to_hz(c.encode("eq1_f", 1000)[1])) == 1000
    assert c.round_lowcut_hz(c.float_to_lowcut(c.encode_setting("lowcut_hz", 100)[1])) == 100
    assert c.console_step("/ch/05/eq/2/f", 0.3333) == pytest.approx(0.335)
    assert c.console_step("/ch/05/eq/2/g", 0.3333) == 0.3333  # gains are not stepped here
    with pytest.raises(c.ParamError):
        c.encode_setting("eq2_type", 6)
    assert not c.is_valid_param("eq2_type") and not c.is_valid_param("lowcut_on")


def test_eq_addresses_cover_the_strip():
    a = c.eq_addresses(5)
    assert a[0] == "/ch/05/eq/on" and a[-2:] == ["/ch/05/preamp/hpon", "/ch/05/preamp/hpf"]
    assert len(a) == 1 + 16 + 2


# --------------------------------------------------------------------- buses, solo and sends


def test_bus_and_send_addresses():
    assert list(c.BUSES) == list(range(1, 17)) and list(c.BUS_EQ_BANDS) == [1, 2, 3, 4, 5, 6]
    assert c.bus(3) == "/bus/03"
    assert c.send_addresses(9, 2) == ("/ch/09/mix/02/on", "/ch/09/mix/02/level")


def test_solo_numbering():
    assert c.solo_address("channel", 5) == "/-stat/solosw/05"
    assert c.solo_address("channel", 32) == "/-stat/solosw/32"
    assert c.solo_address("bus", 1) == "/-stat/solosw/49"
    assert c.solo_address("bus", 3) == "/-stat/solosw/51"
    assert c.solo_address("bus", 16) == "/-stat/solosw/64"
    for kind, n in (("bus", 17), ("bus", 0), ("channel", 33), ("channel", True), ("main", 1)):
        with pytest.raises(c.ParamError):
            c.solo_address(kind, n)


def test_bus_eq_has_six_bands():
    assert c.encode("eq6_g", -2, 5.0, bands=6)[0] == "/eq/6/g"
    assert c.is_valid_param("eq6_g", bands=6)
    assert not c.is_valid_param("eq6_g")
    assert not c.is_valid_param("eq7_g", bands=6)
    with pytest.raises(c.ParamError):
        c.encode("eq5_g", -2, 5.0)
