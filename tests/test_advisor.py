import numpy as np
import pytest

from ai.advisor import TARGET_DB, Advisor
from audio.bands import BAND_CENTERS, BandAnalyzer, LevelFrame
from audio.sources import SyntheticSource

SR = 48000
# The judging these tests were written for, before the live-mix defaults.
OLD = dict(tolerance_db=5.0, persist_s=10.0, slow_s=4.0)


def frames_for(scenario, seconds=40, hop=0.1):
    """Yield (time, LevelFrame) by running a synthetic room through the analyzer."""
    src = SyntheticSource(scenario, SR)
    buf = src._buffer_for(scenario)
    analyzer = BandAnalyzer(SR)
    t = 0.0
    pos = 0
    block = 1024
    while t < seconds:
        if pos + block > buf.size:
            pos = 0
        frame = analyzer.push(buf[pos : pos + block])
        pos += block
        t += block / SR
        if frame is not None:
            yield t, frame


def run(scenario, seconds=40, **kw):
    adv = Advisor(**{**OLD, **kw})
    last = []
    for t, frame in frames_for(scenario, seconds):
        last = adv.update(frame, t)
    return adv, last


def ids(suggestions):
    return {s.id for s in suggestions}


def test_balanced_room_has_no_suggestions():
    adv, out = run("balanced")
    assert out == []
    assert adv.analysis.signal == "ok"
    assert all(b.state == "ok" for b in adv.analysis.bands)


def test_muddy_room_suggests_cutting_250():
    _, out = run("muddy")
    assert "eq:250:cut" in ids(out)
    s = next(s for s in out if s.id == "eq:250:cut")
    assert s.delta_db < 0 and s.param == "eq" and s.centre_hz == 250
    assert "Muddy" in s.title


def test_harsh_room_suggests_cutting_2k():
    _, out = run("harsh")
    assert "eq:2000:cut" in ids(out)


def test_boomy_room_flags_low_end():
    _, out = run("boomy")
    assert ids(out) & {"eq:63:cut", "eq:125:cut"}


def test_issue_must_persist_before_it_is_reported():
    adv = Advisor(**OLD)
    out_early = []
    for t, frame in frames_for("muddy", seconds=6):
        out_early = adv.update(frame, t)
    assert out_early == []  # only about 6 s so far


def test_clipping_is_reported_and_blocks_tone_advice():
    _, out = run("clipping", seconds=15)
    assert ids(out) == {"clip"}


def test_silence_reports_no_sound():
    adv, out = run("silent", seconds=5)
    assert ids(out) == {"silent"}
    assert adv.analysis.signal == "silent"


def test_loudness_limit():
    # 'loud' measures about -25 dBFS(A); with a +100 dB offset that is ~75 dB(A)
    _, out = run("loud", seconds=15, level_limit_db=70.0, spl_offset_db=100.0)
    level = next(s for s in out if s.id == "level")
    assert level.param == "fader" and level.delta_db < 0


def test_loudness_ignored_when_no_limit_set():
    _, out = run("loud", seconds=15)
    assert "level" not in ids(out)


def test_issue_clears_when_room_recovers():
    adv = Advisor(**{**OLD, "persist_s": 5.0})
    t_end = 0.0
    for t, frame in frames_for("muddy", seconds=25):
        out = adv.update(frame, t)
        t_end = t
    assert "eq:250:cut" in ids(out)
    for t, frame in frames_for("balanced", seconds=25):
        out = adv.update(frame, t_end + t)
    assert out == []


def test_at_most_two_tone_suggestions_at_once():
    _, out = run("boomy", seconds=40, max_eq_suggestions=2)
    assert len([s for s in out if s.kind == "eq"]) <= 2


def test_synthetic_balanced_room_matches_advisor_target():
    from ai.advisor import TARGET_DB
    from audio.sources import BALANCED_TILT

    assert BALANCED_TILT == TARGET_DB


def test_room_is_only_declared_settled_after_listening_long_enough():
    adv = Advisor(**OLD)
    flags = []
    for t, frame in frames_for("balanced", seconds=14):
        adv.update(frame, t)
        flags.append((t, adv.analysis.settled))
    assert not any(settled for t, settled in flags if t < 9.9)
    assert flags[-1][1] is True


def made_frame(extra=None, silent=False):
    """A balanced-room LevelFrame, with extra dB on the named bands."""
    extra = extra or {}
    bands = [-35.0 + TARGET_DB[i] + extra.get(c, 0.0) for i, c in enumerate(BAND_CENTERS)]
    level = -90.0 if silent else -28.0
    return LevelFrame(rms_dbfs=level, a_weighted_dbfs=level, peak_dbfs=level + 12.0,
                      clipped=False, bands_db=bands)


def feed(adv, start, seconds, hop=0.1, **kw):
    """Feed one kind of frame on a fake clock; yields (time, suggestions)."""
    for n in range(round(seconds / hop)):
        t = start + n * hop
        yield t, adv.update(made_frame(**kw), t)


def test_one_loud_bar_does_not_flag_a_band():
    adv = Advisor()
    for start, seconds, extra in [(0.0, 30.0, None), (30.0, 3.0, {125: 10.0}), (33.0, 40.0, None)]:
        for _, out in feed(adv, start, seconds, extra=extra):
            assert out == []
            assert all(b.state != "high" for b in adv.analysis.bands)


def test_lasting_mud_is_still_suggested():            # Review Focus 4
    adv = Advisor()
    first = next((t for t, out in feed(adv, 0.0, 60.0, extra={250: 10.0})
                  if "eq:250:cut" in ids(out)), None)
    assert first is not None and first >= 30.0


def test_simulated_muddy_room_is_suggested_within_a_minute():
    adv = Advisor()
    first = next((t for t, frame in frames_for("muddy", seconds=60)
                  if "eq:250:cut" in ids(adv.update(frame, t))), None)
    assert first is not None and first >= 30.0


def test_listening_until_a_full_window_after_silence():   # Review Focus 3
    adv = Advisor()
    list(feed(adv, 0.0, 40.0))
    assert adv.analysis.settled is True
    list(feed(adv, 40.0, 5.0, silent=True))
    assert adv.analysis.settled is False
    for t, _ in feed(adv, 45.0, 31.1):
        if t - 45.0 <= 29.0:
            assert adv.analysis.settled is False
    assert adv.analysis.settled is True


def test_default_target_is_the_live_mix_curve():
    assert Advisor().target_db == [3.0, 3.0, 2.0, 1.0, 0.0, -2.0, -4.5, -8.0]


@pytest.mark.parametrize("seconds, extra_db", [(0.1, 20.0), (3.0, 12.0)])
def test_a_loud_start_after_silence_suggests_nothing(seconds, extra_db):
    adv = Advisor()
    list(feed(adv, 0.0, 40.0))
    list(feed(adv, 40.0, 5.0, silent=True))
    for start, length, extra in [(45.0, seconds, {125: extra_db}), (45.0 + seconds, 90.0, None)]:
        for _, out in feed(adv, start, length, extra=extra):
            assert out == []  # and so the headline stays "Listening" until settled
            if adv.analysis.settled:
                assert all(b.state != "high" for b in adv.analysis.bands)
    assert adv.analysis.settled is True


def test_no_tone_advice_before_settled():
    adv = Advisor()
    for _, out in feed(adv, 0.0, 60.0, extra={250: 10.0}):
        if not adv.analysis.settled:
            assert out == []
    assert "eq:250:cut" in ids(out)
