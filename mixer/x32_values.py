"""Conversions between X32 OSC values and human units, plus address helpers.

The X32 sends and receives most parameters as floats between 0.0 and 1.0.
These helpers translate those to decibels / hertz and back, and build the
OSC addresses for the mixes this app cares about.
"""

from __future__ import annotations

from dataclasses import dataclass

FADER_MIN_DB = -90.0
FADER_MAX_DB = 10.0


def fader_to_db(value: float) -> float:
    """X32 fader float (0..1) to decibels. 0.75 is unity (0 dB)."""
    f = min(max(float(value), 0.0), 1.0)
    if f >= 0.5:
        return f * 40.0 - 30.0
    if f >= 0.25:
        return f * 80.0 - 50.0
    if f >= 0.0625:
        return f * 160.0 - 70.0
    return f * 480.0 - 90.0


def db_to_fader(db: float) -> float:
    """Decibels to X32 fader float (0..1). Inverse of fader_to_db."""
    d = min(max(float(db), FADER_MIN_DB), FADER_MAX_DB)
    if d < -60.0:
        return (d + 90.0) / 480.0
    if d < -30.0:
        return (d + 70.0) / 160.0
    if d < -10.0:
        return (d + 50.0) / 80.0
    return (d + 30.0) / 40.0


def eq_gain_to_db(value: float) -> float:
    """X32 EQ gain float (0..1) to decibels (-15..+15)."""
    return -15.0 + 30.0 * min(max(float(value), 0.0), 1.0)


def db_to_eq_gain(db: float) -> float:
    return (min(max(float(db), -15.0), 15.0) + 15.0) / 30.0


def eq_freq_to_hz(value: float) -> float:
    """X32 EQ frequency float (0..1) to hertz (20 Hz .. 20 kHz, log scale)."""
    return 20.0 * (1000.0 ** min(max(float(value), 0.0), 1.0))


def hz_to_eq_freq(hz: float) -> float:
    """Hertz to the X32 EQ frequency float (0..1). Inverse of eq_freq_to_hz."""
    import math

    hz = min(max(float(hz), 20.0), 20000.0)
    return math.log(hz / 20.0) / math.log(1000.0)


@dataclass(frozen=True)
class MixTarget:
    """A mix this app can read and (within limits) adjust."""

    key: str  # "main" or "stream"
    label: str
    base: str  # OSC path prefix, e.g. "/main/st" or "/mtx/01"

    @property
    def fader(self) -> str:
        return f"{self.base}/mix/fader"

    @property
    def on(self) -> str:
        return f"{self.base}/mix/on"

    def eq_gain(self, band: int) -> str:
        return f"{self.base}/eq/{band}/g"

    def eq_freq(self, band: int) -> str:
        return f"{self.base}/eq/{band}/f"

    def eq_type(self, band: int) -> str:
        return f"{self.base}/eq/{band}/type"

    @property
    def eq_on(self) -> str:
        return f"{self.base}/eq/on"


def main_target() -> MixTarget:
    """The main stereo (LR) mix that feeds the sanctuary PA."""
    return MixTarget("main", "Main PA mix", "/main/st")


def stream_target(matrix: int = 1) -> MixTarget:
    """The matrix that feeds OBS / the livestream."""
    if not 1 <= matrix <= 6:
        raise ValueError("The X32 has matrices 1 to 6")
    return MixTarget("stream", f"Stream mix (Matrix {matrix})", f"/mtx/{matrix:02d}")
