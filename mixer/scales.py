"""Conversions between X32 OSC values and real-world units.

The X32 sends most parameters as floats from 0.0 to 1.0. These functions follow
the mappings in the community X32 OSC protocol documentation (P.-G. Maillot):

* Faders: a four-segment curve, -inf (shown as -90 dB) to +10 dB, 1024 steps.
* EQ gain: linear, -15 dB to +15 dB, in 0.25 dB steps.
* EQ frequency: logarithmic, 20 Hz to 20 kHz, 201 steps.
* EQ Q: logarithmic, 10 down to 0.3, 72 steps.
"""

from __future__ import annotations

import math

FADER_MIN_DB = -90.0
FADER_MAX_DB = 10.0
EQ_GAIN_MIN_DB = -15.0
EQ_GAIN_MAX_DB = 15.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fader_to_db(value: float) -> float:
    """Convert an X32 fader float (0..1) to dB. 0.0 is reported as -90 dB."""
    v = _clamp(float(value), 0.0, 1.0)
    if v >= 0.5:
        return v * 40.0 - 30.0
    if v >= 0.25:
        return v * 80.0 - 50.0
    if v >= 0.0625:
        return v * 160.0 - 70.0
    return v * 480.0 - 90.0


def db_to_fader(db: float) -> float:
    """Convert dB to the nearest X32 fader float (0..1), quantised to 1024 steps."""
    d = _clamp(float(db), FADER_MIN_DB, FADER_MAX_DB)
    if d < -60.0:
        v = (d + 90.0) / 480.0
    elif d < -30.0:
        v = (d + 70.0) / 160.0
    elif d < -10.0:
        v = (d + 50.0) / 80.0
    else:
        v = (d + 30.0) / 40.0
    return round(v * 1023.0) / 1023.0


def eq_gain_to_db(value: float) -> float:
    return _clamp(float(value), 0.0, 1.0) * 30.0 - 15.0


def db_to_eq_gain(db: float) -> float:
    d = _clamp(float(db), EQ_GAIN_MIN_DB, EQ_GAIN_MAX_DB)
    d = round(d * 4.0) / 4.0  # 0.25 dB steps
    return (d + 15.0) / 30.0


def eq_freq_to_hz(value: float) -> float:
    return 20.0 * 1000.0 ** _clamp(float(value), 0.0, 1.0)


def hz_to_eq_freq(hz: float) -> float:
    h = _clamp(float(hz), 20.0, 20000.0)
    v = math.log(h / 20.0) / math.log(1000.0)
    return round(v * 200.0) / 200.0


def eq_q_to_value(value: float) -> float:
    """Convert an X32 Q float (0..1) to a Q factor (10 down to 0.3)."""
    return 10.0 * (0.3 / 10.0) ** _clamp(float(value), 0.0, 1.0)


def q_to_eq_q(q: float) -> float:
    qq = _clamp(float(q), 0.3, 10.0)
    v = math.log(qq / 10.0) / math.log(0.3 / 10.0)
    return round(v * 71.0) / 71.0
