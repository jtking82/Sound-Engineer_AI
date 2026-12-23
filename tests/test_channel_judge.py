import math

import pytest

from ai.channel_judge import ChannelJudge, group_rta
from ai.instruments import Instrument
from audio.bands import BAND_CENTERS
from mixer.x32_meters import RTA_FREQS

FLAT = [-40.0] * 8


def fake_instrument(from_hz, to_hz, target_db=None):
    if target_db is None:
        target_db = {c: 0.0 for c in BAND_CENTERS if from_hz <= c <= to_hz}
    return Instrument(id="fake", label="Fake", keywords=(), lowcut_hz=None, bands=(),
                      judge_from_hz=from_hz, judge_to_hz=to_hz, target_db=target_db)


def reading(**changes):
    """A flat reading with some bands moved, e.g. reading(hz125=10)."""
    out = list(FLAT)
    for key, db in changes.items():
        out[BAND_CENTERS.index(int(key[2:]))] += db
    return out


def judged(r, inst=None, **kwargs):
    j = ChannelJudge(**kwargs)
    j.add(9, r)
    j.add(9, r)
    return j.finding(9, inst or fake_instrument(63, 8000))


def test_group_rta_flat_input_gives_flat_output():
    assert group_rta([-40.0] * 100) == pytest.approx([-40.0] * 8, abs=0.01)


def test_group_rta_puts_a_tone_in_its_own_octave():
    db = [-80.0] * 100
    db[min(range(100), key=lambda i: abs(RTA_FREQS[i] - 1000))] = -10.0
    grouped = group_rta(db)
    assert grouped.index(max(grouped)) == BAND_CENTERS.index(1000)
    assert [v for i, v in enumerate(grouped) if i != 4] == pytest.approx([-80.0] * 7)


def test_group_rta_averages_power_not_decibels():
    bins = [i for i, f in enumerate(RTA_FREQS) if 707.2 <= f < 1414.2]
    db = [-100.0] * 100
    db[bins[0]] = -10.0
    expected = -10.0 - 10 * math.log10(len(bins))
    assert group_rta(db)[4] == pytest.approx(expected, abs=0.01)


def test_boomy_kick_gets_a_cut_at_125():
    inst = fake_instrument(from_hz=63, to_hz=4000)          # flat target
    j = ChannelJudge()
    r = reading(hz125=10)                                   # +10 dB at 125 Hz
    j.add(9, r)
    assert j.finding(9, inst) is None                       # one visit is not enough
    j.add(9, r)
    f = j.finding(9, inst)
    assert f.centre_hz == 125 and f.delta_db == pytest.approx(-2.0) and f.word == "Boomy"
    assert f.dev_db == pytest.approx(10.0)


def test_cut_is_gentle_when_only_just_over():
    f = judged(reading(hz500=4.5), tolerance_db=4.0)
    assert f.centre_hz == 500 and f.delta_db == pytest.approx(-2.0)
    f = judged(reading(hz500=1.5), tolerance_db=1.0)
    assert f.delta_db == pytest.approx(-1.0)


def test_within_tolerance_is_left_alone():
    assert judged(reading(hz500=4.0)) is None


def test_hole_gets_a_small_boost():
    f = judged(reading(hz1000=-9))
    assert f.centre_hz == 1000 and f.delta_db == 1.0 and f.word == "Distant"
    assert f.dev_db == pytest.approx(-9.0)


def test_shallow_hole_is_left_alone():
    assert judged(reading(hz1000=-6)) is None


def test_edge_bands_are_never_boosted():
    assert judged(reading(hz63=-20)) is None


def test_level_is_compared_with_the_target_shape():
    target = {c: 0.0 for c in BAND_CENTERS}
    target[125] = 10.0
    inst = fake_instrument(63, 8000, target)
    assert judged(reading(hz125=10), inst) is None


def test_band_missing_from_the_target_counts_as_zero():
    f = judged(reading(hz125=10), fake_instrument(63, 8000, {}))
    assert f.centre_hz == 125


def test_quiet_visit_is_skipped():
    j = ChannelJudge()
    assert not j.add(5, [-80.0] * 8) and j.quiet(5)


def test_quiet_follows_the_latest_visit_and_keeps_readings():
    inst = fake_instrument(63, 8000)
    j = ChannelJudge()
    assert not j.quiet(9)
    j.add(9, reading(hz125=10))
    j.add(9, [-80.0] * 8)
    assert j.quiet(9)
    assert j.add(9, reading(hz125=10)) and not j.quiet(9)
    assert j.finding(9, inst).centre_hz == 125


def test_only_the_last_visits_are_remembered():
    j = ChannelJudge(memory=2)
    j.add(9, reading(hz125=10))
    j.add(9, FLAT)
    j.add(9, FLAT)
    assert j.finding(9, fake_instrument(63, 8000)) is None


def test_channels_are_kept_apart():
    j = ChannelJudge()
    j.add(9, reading(hz125=10))
    j.add(10, reading(hz125=10))
    assert j.finding(9, fake_instrument(63, 8000)) is None


def test_bands_outside_the_range_are_not_judged():
    inst = fake_instrument(from_hz=63, to_hz=1000)
    r = reading(hz8000=20)                                  # way up, but out of range
    assert judged(r, inst) is None


def test_forget_resets():
    inst = fake_instrument(63, 8000)
    j = ChannelJudge()
    j.add(9, reading(hz125=10))
    j.add(9, reading(hz125=10))
    j.forget(9)
    j.add(9, reading(hz125=10))
    assert j.finding(9, inst) is None
    j.forget(12)                                            # unknown channel is fine


def test_a_hole_that_cannot_be_boosted_does_not_hide_a_cut():
    f = judged(reading(hz63=-15, hz250=10), fake_instrument(63, 4000))
    assert f.centre_hz == 250 and f.delta_db == pytest.approx(-2.0) and f.word == "Muddy"


def test_a_cut_comes_before_a_larger_boost():
    f = judged(reading(hz1000=-15, hz250=5))
    assert f.centre_hz == 250 and f.delta_db < 0
