"""Live octave-band analysis of a microphone signal.

Feed blocks of mono samples to ``BandAnalyzer.push``. About every ``hop``
seconds it returns a ``LevelFrame`` with the smoothed level in each octave
band, the overall level, the peak, and whether the input clipped.

All levels are in dB relative to digital full scale ("dBFS"). They only
become sound pressure levels (dB SPL) once a calibration offset is applied
(see ``app/settings.py``). Band powers use Parseval-style window power
normalisation, so a band's level is the true mean-square level of the
signal inside that band for both tones and noise.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

# Octave band centres used for display and advice. 31.5 Hz and 16 kHz are left
# out: ordinary measurement mics and rooms make them unreliable.
BAND_CENTERS = [63, 125, 250, 500, 1000, 2000, 4000, 8000]

# Standard A-weighting at each centre frequency, in dB.
A_WEIGHTING_DB = {63: -26.2, 125: -16.1, 250: -8.6, 500: -3.2,
                  1000: 0.0, 2000: 1.2, 4000: 1.0, 8000: -1.1}

FLOOR_DB = -120.0
CLIP_LEVEL = 0.999


def to_db(power: float) -> float:
    return 10.0 * math.log10(power) if power > 1e-12 else FLOOR_DB


@dataclass
class LevelFrame:
    bands_db: list[float]  # one value per entry of BAND_CENTERS
    rms_dbfs: float
    peak_dbfs: float
    a_weighted_dbfs: float
    clipped: bool
    timestamp: float = field(default_factory=time.time)


class BandAnalyzer:
    def __init__(
        self,
        sample_rate: int = 48000,
        fft_size: int = 8192,
        hop_seconds: float = 0.1,
        smoothing_seconds: float = 0.6,
    ) -> None:
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self.hop = max(1, int(hop_seconds * sample_rate))
        self._alpha = 1.0 - math.exp(-hop_seconds / smoothing_seconds)

        self._window = np.hanning(fft_size).astype(np.float64)
        # Power normalisation so that sum(P_k) equals the mean square of the signal.
        self._norm = 2.0 / (fft_size * float(np.sum(self._window ** 2)))
        freqs = np.fft.rfftfreq(fft_size, d=1.0 / sample_rate)
        self._band_masks = []
        for centre in BAND_CENTERS:
            lo, hi = centre / math.sqrt(2.0), centre * math.sqrt(2.0)
            self._band_masks.append((freqs >= lo) & (freqs < hi))
        self._a_gain = np.array(
            [10.0 ** (A_WEIGHTING_DB[c] / 10.0) for c in BAND_CENTERS]
        )

        self._ring = np.zeros(fft_size, dtype=np.float64)
        self._filled = 0
        self._since_frame = 0
        self._peak = 0.0
        self._clipped = False
        self._smoothed: Optional[np.ndarray] = None

    def push(self, samples: np.ndarray) -> Optional[LevelFrame]:
        """Add a block of mono samples. Returns a frame when one is due."""
        block = np.asarray(samples, dtype=np.float64).reshape(-1)
        if block.size == 0:
            return None

        self._peak = max(self._peak, float(np.max(np.abs(block))))
        if self._peak >= CLIP_LEVEL:
            self._clipped = True

        n = min(block.size, self.fft_size)
        self._ring = np.roll(self._ring, -n)
        self._ring[-n:] = block[-n:]
        self._filled = min(self.fft_size, self._filled + block.size)
        self._since_frame += block.size

        if self._filled < self.fft_size or self._since_frame < self.hop:
            return None
        self._since_frame = 0
        return self._make_frame()

    def _make_frame(self) -> LevelFrame:
        windowed = self._ring * self._window
        spectrum = np.fft.rfft(windowed)
        power = (np.abs(spectrum) ** 2) * self._norm
        power[0] *= 0.5  # DC and Nyquist are not doubled in a one-sided spectrum
        band_power = np.array([power[mask].sum() for mask in self._band_masks])

        if self._smoothed is None:
            self._smoothed = band_power
        else:
            self._smoothed += self._alpha * (band_power - self._smoothed)

        rms_power = float(np.mean(self._ring ** 2))
        frame = LevelFrame(
            bands_db=[to_db(p) for p in self._smoothed],
            rms_dbfs=to_db(rms_power),
            peak_dbfs=to_db(self._peak ** 2),
            a_weighted_dbfs=to_db(float(np.sum(self._smoothed * self._a_gain))),
            clipped=self._clipped,
        )
        self._peak = 0.0
        self._clipped = False
        return frame
