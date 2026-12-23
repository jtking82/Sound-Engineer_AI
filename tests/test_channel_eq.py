from dataclasses import replace

import pytest

from ai.channel_eq import (
    ChannelEq,
    band_hz_text,
    describe_changes,
    is_flat,
    lowcut_text,
    preset_writes,
    read_channel_eq,
)
from ai.instruments import load_instruments
from mixer import x32_channels as xc
from mixer.x32_values import eq_freq_to_hz

FLAT_HZ = [100, 500, 2000, 8000]


def flat_raw(n, gains=(0, 0, 0, 0), eq_on=True, lowcut_on=False, lowcut_hz=20.0):
    """Raw values like a simulator's flat strip."""
    base = xc.ch(n)
    raw = {f"{base}/eq/on": int(eq_on)}
    for band, (hz, gain) in enumerate(zip(FLAT_HZ, gains), start=1):
        for address, value in (
            xc.encode_setting(f"eq{band}_type", xc.EQ_TYPE_PEQ),
            xc.encode(f"eq{band}_f", hz),
            xc.encode(f"eq{band}_g", gain),
            xc.encode(f"eq{band}_q", 2.0),
        ):
            raw[base + address] = value
    for address, value in (xc.encode_setting("lowcut_on", lowcut_on),
                           xc.encode_setting("lowcut_hz", lowcut_hz)):
        raw[base + address] = value
    return raw


def eq(**kwargs) -> ChannelEq:
    return read_channel_eq(5, flat_raw(5, **kwargs).get)


def writes_for(raw, instrument, n=5):
    inst = load_instruments()[instrument]
    return preset_writes(n, read_channel_eq(n, raw.get), raw.get, inst)


def apply(raw, writes):
    return {**raw, **{w.address: w.raw for w in writes}}


def test_read_channel_eq_decodes_values():
    current = eq(gains=[0, -2, 1.5, 0], lowcut_on=True, lowcut_hz=100)
    assert current.eq_on and current.lowcut_on
    # Frequency and Q are sent in the console's steps, so they read back within half a step.
    assert current.lowcut_hz == pytest.approx(100, rel=0.016)
    band = current.bands[1]
    assert band.type == xc.EQ_TYPE_PEQ
    assert band.hz == pytest.approx(500, rel=0.018)
    assert band.gain_db == pytest.approx(-2)
    assert band.q == pytest.approx(2.0, rel=0.026)


def test_flat_rules():
    assert is_flat(eq(gains=[0, 0.25, -0.25, 0], lowcut_on=False))
    assert not is_flat(eq(gains=[0, -1, 0, 0], lowcut_on=False))
    assert not is_flat(eq(gains=[0, 0, 0, 0], lowcut_on=True))
    assert is_flat(eq(gains=[0, -6, 0, 0], lowcut_on=True, eq_on=False))   # EQ off counts as flat


def test_unknown_value_means_no_reading():
    for address in xc.eq_addresses(5):
        raw = flat_raw(5)
        del raw[address]
        assert read_channel_eq(5, raw.get) is None, address


def test_preset_writes_acoustic():
    raw = flat_raw(5)
    writes = writes_for(raw, "acoustic_guitar")
    addrs = [w.address for w in writes]
    assert "/ch/05/preamp/hpon" in addrs and "/ch/05/preamp/hpf" in addrs
    assert all(a.startswith("/ch/05/") for a in addrs)
    assert {w.kind for w in writes if w.address.endswith("/g")} == {"gain"}
    assert {w.kind for w in writes if not w.address.endswith("/g")} == {"setting"}
    assert all(w.before_raw == raw[w.address] for w in writes)
    assert describe_changes(writes) == [
        {"what": "Low cut", "before": "Off", "after": "100 Hz"},
        {"what": "Band 2", "before": "Flat", "after": "\u22122 dB at 250 Hz"},
        {"what": "Band 3", "before": "Flat", "after": "+1.5 dB at 5 kHz"},
    ]


def test_write_order_values_and_eq_switched_on():
    raw = flat_raw(5, gains=[3, 0, 0, -1], eq_on=False)
    writes = writes_for(raw, "acoustic_guitar")
    assert [w.address.removeprefix("/ch/05/") for w in writes] == [
        "eq/on", "preamp/hpon", "preamp/hpf",
        "eq/2/f", "eq/2/q", "eq/2/g",
        "eq/3/f", "eq/3/q", "eq/3/g",
        "eq/1/g", "eq/4/g",
    ]
    values = {w.address: w.raw for w in writes}
    assert values["/ch/05/eq/on"] == 1 and values["/ch/05/preamp/hpon"] == 1
    assert values["/ch/05/preamp/hpf"] == pytest.approx(0.54)  # the console step nearest 100 Hz
    assert values["/ch/05/eq/2/g"] == pytest.approx(xc.encode("eq2_g", -2)[1])
    assert values["/ch/05/eq/1/g"] == pytest.approx(0.5)
    rows = describe_changes(writes)
    assert [r["what"] for r in rows] == ["Low cut", "EQ", "Band 2", "Band 3", "Band 1", "Band 4"]
    assert rows[1] == {"what": "EQ", "before": "Off", "after": "On"}
    assert rows[4] == {"what": "Band 1", "before": "+3 dB at 100 Hz", "after": "Flat"}


def test_band_type_is_written_when_it_differs():
    raw = flat_raw(5)
    raw["/ch/05/eq/2/type"] = xc.EQ_TYPE_VEQ
    writes = writes_for(raw, "acoustic_guitar")
    write = next(w for w in writes if w.address == "/ch/05/eq/2/type")
    assert (write.raw, write.before_raw, write.kind) == (xc.EQ_TYPE_PEQ, xc.EQ_TYPE_VEQ, "setting")
    band2 = [w.address for w in writes if "/eq/2/" in w.address]
    assert band2[0] == "/ch/05/eq/2/type"


def test_unchanged_values_are_left_out():
    raw = flat_raw(5, gains=[0.25, 0, 0, -0.25])
    after = apply(raw, writes_for(raw, "acoustic_guitar"))
    assert after["/ch/05/eq/1/g"] == raw["/ch/05/eq/1/g"]      # nearly flat: left alone
    after["/ch/05/eq/2/f"] += 5e-5                              # console rounding
    assert writes_for(after, "acoustic_guitar") == []


def test_preset_without_low_cut_leaves_it_alone():
    raw = flat_raw(5, lowcut_on=True, lowcut_hz=150)
    inst = replace(load_instruments()["acoustic_guitar"], lowcut_hz=None)
    writes = preset_writes(5, read_channel_eq(5, raw.get), raw.get, inst)
    assert writes and not any("/preamp/" in w.address for w in writes)


def test_leave_alone_gets_no_writes():
    raw = flat_raw(5, gains=[0, -6, 0, 0], eq_on=False)
    assert writes_for(raw, "leave_alone") == []


def test_row_describes_whole_band_when_only_shape_changes():
    raw = flat_raw(5)
    raw = apply(raw, writes_for(raw, "acoustic_guitar"))
    raw["/ch/05/eq/2/q"] = xc.encode("eq2_q", 4.0)[1]
    assert describe_changes(writes_for(raw, "acoustic_guitar")) == [
        {"what": "Band 2", "before": "\u22122 dB at 250 Hz",
         "after": "\u22122 dB at 250 Hz, new shape"},
    ]


@pytest.mark.parametrize("kind, name", [(xc.EQ_TYPE_LCUT, "Low cut"),
                                        (xc.EQ_TYPE_HCUT, "High cut")])
def test_cut_filter_outside_the_preset_is_made_parametric(kind, name):
    raw = flat_raw(5)
    raw["/ch/05/eq/1/type"] = kind
    assert is_flat(read_channel_eq(5, raw.get))   # types do not count towards flat
    writes = writes_for(raw, "acoustic_guitar")
    band1 = [w for w in writes if "/eq/1/" in w.address]
    assert [(w.address, w.raw, w.before_raw, w.kind) for w in band1] == [
        ("/ch/05/eq/1/type", xc.EQ_TYPE_PEQ, kind, "setting")]
    assert {"what": "Band 1", "before": f"{name} filter at 100 Hz",
            "after": "Flat"} in describe_changes(writes)


def test_cut_filter_with_gain_is_zeroed_before_its_type_changes():
    raw = flat_raw(5, gains=[-6, 0, 0, 0])
    raw["/ch/05/eq/1/type"] = xc.EQ_TYPE_LCUT
    writes = writes_for(raw, "acoustic_guitar")
    assert [w.address for w in writes if "/eq/1/" in w.address] == [
        "/ch/05/eq/1/g", "/ch/05/eq/1/type"]


def test_every_console_frequency_step_has_its_own_name():
    bands = [band_hz_text(eq_freq_to_hz(i / xc.EQ_FREQ_STEPS)) for i in range(xc.EQ_FREQ_STEPS + 1)]
    cuts = [lowcut_text(xc.float_to_lowcut(i / xc.LOWCUT_STEPS)) for i in range(xc.LOWCUT_STEPS + 1)]
    assert len(set(bands)) == len(bands)
    assert len(set(cuts)) == len(cuts)


def test_a_setting_within_half_a_console_step_is_not_written_again():
    raw = flat_raw(5)
    first = apply(raw, writes_for(raw, "acoustic_guitar"))
    # A console with slightly different steps reads the frequency, Q and low cut back a little off.
    nudged = dict(first)
    for address, steps in (("/ch/05/eq/2/f", xc.EQ_FREQ_STEPS), ("/ch/05/eq/2/q", xc.EQ_Q_STEPS),
                           ("/ch/05/preamp/hpf", xc.LOWCUT_STEPS)):
        nudged[address] = first[address] + 0.45 / steps
    assert writes_for(nudged, "acoustic_guitar") == []
    nudged["/ch/05/eq/2/f"] = first["/ch/05/eq/2/f"] + 1.0 / xc.EQ_FREQ_STEPS  # a whole step off
    assert [w.address for w in writes_for(nudged, "acoustic_guitar")] == ["/ch/05/eq/2/f"]
