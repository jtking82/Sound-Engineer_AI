import numpy as np
import pytest

from audio.bands import BAND_CENTERS, BandAnalyzer
from audio.sources import SCENARIOS, SyntheticSource

SR = 48000


def run(analyzer, signal, block=1024):
    frame = None
    for i in range(0, len(signal) - block, block):
        out = analyzer.push(signal[i : i + block])
        if out is not None:
            frame = out
    return frame


def sine(freq, amplitude, seconds=3.0):
    t = np.arange(int(SR * seconds)) / SR
    return amplitude * np.sin(2 * np.pi * freq * t)


def test_sine_level_lands_in_correct_band():
    frame = run(BandAnalyzer(SR), sine(1000, 0.1))
    expected = 20 * np.log10(0.1 / np.sqrt(2))  # RMS of a sine, in dBFS
    idx = BAND_CENTERS.index(1000)
    assert frame.bands_db[idx] == pytest.approx(expected, abs=0.5)
    assert frame.rms_dbfs == pytest.approx(expected, abs=0.5)
    # every other band is far quieter
    others = [v for i, v in enumerate(frame.bands_db) if i != idx]
    assert max(others) < expected - 25


def test_peak_and_clipping_flags():
    quiet = run(BandAnalyzer(SR), sine(500, 0.2))
    assert not quiet.clipped
    assert quiet.peak_dbfs == pytest.approx(20 * np.log10(0.2), abs=0.2)

    loud = run(BandAnalyzer(SR), np.clip(sine(500, 1.5), -1, 1))
    assert loud.clipped


def test_silence_reports_floor():
    frame = run(BandAnalyzer(SR), np.zeros(SR * 2))
    assert frame.rms_dbfs <= -100


def test_no_frame_until_enough_audio():
    analyzer = BandAnalyzer(SR)
    assert analyzer.push(np.zeros(1024)) is None


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_synthetic_scenarios_render_at_target_level(name):
    src = SyntheticSource(name, SR)
    buf = src._buffer_for(name)
    rms_db = 20 * np.log10(np.sqrt(np.mean(buf.astype(np.float64) ** 2)) + 1e-12)
    spec = SCENARIOS[name]
    if spec.get("clip"):
        assert np.max(np.abs(buf)) >= 0.999
    else:
        assert rms_db == pytest.approx(spec["level_dbfs"], abs=0.6)


def test_muddy_scenario_has_more_low_mid_than_balanced():
    def bands(name):
        src = SyntheticSource(name, SR)
        return run(BandAnalyzer(SR), src._buffer_for(name)[: SR * 4]).bands_db

    balanced, muddy = bands("balanced"), bands("muddy")
    i = BAND_CENTERS.index(250)
    # shapes are compared relative to 1 kHz so overall level cancels out
    j = BAND_CENTERS.index(1000)
    assert (muddy[i] - muddy[j]) - (balanced[i] - balanced[j]) > 6
