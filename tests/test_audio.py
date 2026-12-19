import numpy as np
import pytest

from audio.bands import OCTAVE_CENTERS, analyze_block, average_frames
from audio.synthetic import FakeRoom, EqBand, PROFILES

SR = 48000


def sine(hz, amplitude=1.0, n=16384):
    t = np.arange(n) / SR
    return amplitude * np.sin(2 * np.pi * hz * t)


def test_full_scale_sine_reads_minus_3_db():
    frame = analyze_block(sine(1000), SR)
    assert frame.level_db == pytest.approx(-3.0, abs=0.05)
    assert frame.band(1000) == pytest.approx(-3.0, abs=0.1)
    assert all(frame.band(hz) < -60 for hz in OCTAVE_CENTERS if hz != 1000)


def test_two_tones_land_in_their_bands():
    frame = analyze_block(sine(440, 0.7) + sine(1000, 0.3), SR)
    assert frame.band(500) == pytest.approx(20 * np.log10(0.7) - 3, abs=0.3)
    assert frame.band(1000) == pytest.approx(20 * np.log10(0.3) - 3, abs=0.3)


def test_clipping_detected():
    frame = analyze_block(np.clip(sine(200, 2.0), -1, 1), SR)
    assert frame.clip_fraction > 0.3
    assert frame.peak_db == pytest.approx(0.0, abs=0.01)


def test_silence_is_floored():
    frame = analyze_block(np.zeros(4096), SR)
    assert frame.level_db == -120.0


def test_average_frames_is_power_average():
    a = analyze_block(sine(1000, 1.0), SR)
    b = analyze_block(sine(1000, 0.0001), SR)
    assert average_frames([a, b]).level_db == pytest.approx(-6.0, abs=0.1)


def test_every_fake_room_profile_runs():
    for profile in PROFILES:
        frame = analyze_block(FakeRoom(profile, pace=False, seed=1).read(), SR)
        assert np.isfinite(frame.level_db)


def test_unknown_profile_rejected():
    with pytest.raises(ValueError):
        FakeRoom("spooky")


def test_fake_room_follows_the_mixer_eq():
    flat = FakeRoom("muddy", pace=False, seed=2, mixer=lambda: (0.0, []))
    cut = FakeRoom("muddy", pace=False, seed=2,
                   mixer=lambda: (0.0, [EqBand(250.0, -8.0, 2.0, 2)]))
    before = analyze_block(flat.read(), SR)
    after = analyze_block(cut.read(), SR)
    assert after.band(250) < before.band(250) - 5


def test_fake_room_follows_the_fader():
    room = FakeRoom("balanced", pace=False, seed=3, mixer=lambda: (-6.0, []))
    assert analyze_block(room.read(), SR).level_db == pytest.approx(-30.0, abs=0.5)
