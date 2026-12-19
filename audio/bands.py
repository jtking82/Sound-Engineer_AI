"""Level and octave-band analysis of a block of audio.

All levels are relative to digital full scale (dBFS), measured from whatever
microphone is connected. They are NOT calibrated sound-pressure (dB SPL)
readings. They are good for comparing the room's balance from moment to moment,
which is what the assistant needs.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

# Octave band centre frequencies in Hz.
OCTAVE_CENTERS: tuple[int, ...] = (63, 125, 250, 500, 1000, 2000, 4000, 8000)

BAND_NAMES: dict[int, str] = {
    63: "deep bass (boom)",
    125: "bass",
    250: "low-mids (mud)",
    500: "low-mids (boxiness)",
    1000: "mids",
    2000: "upper mids (harshness)",
    4000: "presence (harshness)",
    8000: "treble (sizzle)",
}

# The balance a typical live room is aimed at: gently rolling off the treble.
# Values are dB per octave band, relative to each other (only the shape matters).
DEFAULT_HOUSE_CURVE: dict[int, float] = {
    63: 2.0, 125: 2.0, 250: 1.0, 500: 0.0,
    1000: 0.0, 2000: -1.0, 4000: -2.5, 8000: -5.0,
}

FLOOR_DB = -120.0
CLIP_THRESHOLD = 0.999


@dataclass(frozen=True)
class AudioFrame:
    timestamp: float
    level_db: float                  # RMS level, dBFS (a full-scale sine reads -3)
    peak_db: float                   # highest sample, dBFS
    clip_fraction: float             # share of samples at full scale
    bands_db: tuple[float, ...]      # one value per OCTAVE_CENTERS entry
    sample_rate: int

    def band(self, center: int) -> float:
        return self.bands_db[OCTAVE_CENTERS.index(center)]

    def to_dict(self) -> dict:
        return {
            "level_db": round(self.level_db, 1),
            "peak_db": round(self.peak_db, 1),
            "clip_fraction": self.clip_fraction,
            "bands": [{"hz": hz, "db": round(db, 1)}
                      for hz, db in zip(OCTAVE_CENTERS, self.bands_db)],
        }


def _db_power(value: float) -> float:
    return max(FLOOR_DB, 10.0 * np.log10(max(value, 1e-30)))


def band_edges(center: float) -> tuple[float, float]:
    return center / np.sqrt(2.0), center * np.sqrt(2.0)


def analyze_block(samples: np.ndarray, sample_rate: int,
                  timestamp: float | None = None) -> AudioFrame:
    """Analyse one block of mono audio (floats, -1..1)."""
    x = np.asarray(samples, dtype=np.float64).reshape(-1)
    if x.size < 256:
        raise ValueError("Need at least 256 samples to analyse")

    mean_square = float(np.mean(x ** 2))
    peak = float(np.max(np.abs(x)))
    clip_fraction = float(np.mean(np.abs(x) >= CLIP_THRESHOLD))

    window = np.hanning(x.size)
    spectrum = np.fft.rfft(x * window)
    power = np.abs(spectrum) ** 2
    freqs = np.fft.rfftfreq(x.size, d=1.0 / sample_rate)
    # Scale so that the band powers add up to the signal's mean square.
    scale = 2.0 / (x.size * np.sum(window ** 2))

    bands = []
    for center in OCTAVE_CENTERS:
        low, high = band_edges(center)
        mask = (freqs >= low) & (freqs < high)
        bands.append(float(_db_power(float(np.sum(power[mask]) * scale))))

    return AudioFrame(
        timestamp=time.time() if timestamp is None else timestamp,
        level_db=float(_db_power(mean_square)),
        peak_db=float(max(FLOOR_DB, 20.0 * np.log10(max(peak, 1e-30)))),
        clip_fraction=clip_fraction,
        bands_db=tuple(bands),
        sample_rate=sample_rate,
    )


def average_frames(frames: list[AudioFrame]) -> AudioFrame:
    """Average several frames by power, which smooths out moment-to-moment noise."""
    if not frames:
        raise ValueError("No frames to average")

    def power_mean(values):
        return float(_db_power(float(np.mean(10.0 ** (np.asarray(values) / 10.0)))))

    return AudioFrame(
        timestamp=frames[-1].timestamp,
        level_db=power_mean([f.level_db for f in frames]),
        peak_db=max(f.peak_db for f in frames),
        clip_fraction=max(f.clip_fraction for f in frames),
        bands_db=tuple(power_mean([f.bands_db[i] for f in frames])
                       for i in range(len(OCTAVE_CENTERS))),
        sample_rate=frames[-1].sample_rate,
    )
