"""A fake room for testing without a microphone.

FakeRoom produces noise shaped like a live mix, with problems you can switch on
(muddy, harsh, boomy, thin, loud, clipping, silent). It can also follow a
"mixer" callback, so cutting 250 Hz on the simulated console's Main EQ makes
the fake room less muddy. That lets the whole assistant loop be tested
without a real room, microphone or console.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .bands import DEFAULT_HOUSE_CURVE, OCTAVE_CENTERS

BASE_LEVEL_DB = -24.0  # RMS level of the "balanced" room

# dB offsets per octave band, plus an overall level offset.
PROFILES: dict[str, dict] = {
    "balanced": {},
    "muddy": {"bands": {125: 2.0, 250: 8.0, 500: 5.0}},
    "harsh": {"bands": {2000: 6.0, 4000: 8.0}},
    "boomy": {"bands": {63: 9.0, 125: 7.0}},
    "thin": {"bands": {63: -9.0, 125: -8.0, 250: -5.0}},
    "loud": {"level": 8.0},
    "clipping": {"level": 24.0},
    "silent": {"level": -60.0},
}


@dataclass(frozen=True)
class EqBand:
    freq_hz: float
    gain_db: float
    q: float
    type: int      # X32 EQ type: 0 LCut, 1 LShv, 2 PEQ, 3 VEQ, 4 HShv, 5 HCut


MixerState = Callable[[], tuple[float, list[EqBand]]]  # (fader dB, EQ bands)


def eq_response_db(freqs: np.ndarray, bands: list[EqBand]) -> np.ndarray:
    """Approximate gain in dB of an EQ at each frequency (good enough to test with)."""
    f = np.maximum(freqs, 1.0)
    total = np.zeros_like(f, dtype=np.float64)
    for band in bands:
        ratio = f / band.freq_hz
        if band.type in (2, 3):
            total += band.gain_db / (1.0 + (band.q * (ratio - 1.0 / ratio)) ** 2)
        elif band.type == 1:
            total += band.gain_db / (1.0 + ratio ** 2)
        elif band.type == 4:
            total += band.gain_db * ratio ** 2 / (1.0 + ratio ** 2)
    return total


class FakeRoom:
    def __init__(self, profile: str = "balanced", sample_rate: int = 48000,
                 block_size: int = 16384, mixer: MixerState | None = None,
                 pace: bool = True, seed: int | None = None):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.mixer = mixer
        self.pace = pace
        self._rng = np.random.default_rng(seed)
        self._next_time = time.monotonic()
        self.profile = profile
        self.set_profile(profile)

    @property
    def name(self) -> str:
        return f"Simulated room ({self.profile})"

    def set_profile(self, profile: str) -> None:
        if profile not in PROFILES:
            raise ValueError(f"Unknown room profile {profile!r}. "
                             f"Choose from: {', '.join(PROFILES)}")
        self.profile = profile

    def _shape_db(self, freqs: np.ndarray) -> np.ndarray:
        offsets = dict(DEFAULT_HOUSE_CURVE)
        for hz, db in PROFILES[self.profile].get("bands", {}).items():
            offsets[hz] += db
        log_centers = np.log2(np.array(OCTAVE_CENTERS, dtype=np.float64))
        values = np.array([offsets[hz] for hz in OCTAVE_CENTERS])
        return np.interp(np.log2(np.maximum(freqs, 1.0)), log_centers, values)

    def read(self) -> np.ndarray:
        """Return the next block of audio (blocks in real time when pace=True)."""
        if self.pace:
            self._next_time += self.block_size / self.sample_rate
            delay = self._next_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                self._next_time = time.monotonic()

        n = self.block_size
        freqs = np.fft.rfftfreq(n, d=1.0 / self.sample_rate)
        shape_db = self._shape_db(freqs)
        fader_db = 0.0
        if self.mixer is not None:
            fader_db, eq = self.mixer()
            shape_db = shape_db + eq_response_db(freqs, eq)

        # Pink noise (equal energy per octave) shaped by the room and the EQ.
        amplitude = 10.0 ** (shape_db / 20.0) / np.sqrt(np.maximum(freqs, 20.0))
        amplitude[freqs < 30.0] = 0.0
        amplitude[freqs > 16000.0] = 0.0
        phases = self._rng.standard_normal(freqs.size) + 1j * self._rng.standard_normal(freqs.size)
        signal = np.fft.irfft(amplitude * phases, n=n)

        # Set the level from the shape of the balanced room, so EQ changes move
        # the overall level too, as they do in real life.
        reference = 10.0 ** (self._shape_db(freqs) / 20.0) / np.sqrt(np.maximum(freqs, 20.0))
        reference[(freqs < 30.0) | (freqs > 16000.0)] = 0.0
        ratio = np.sqrt(np.sum(amplitude ** 2) / max(np.sum(reference ** 2), 1e-30))
        rms = float(np.sqrt(np.mean(signal ** 2))) or 1e-12
        level_db = BASE_LEVEL_DB + PROFILES[self.profile].get("level", 0.0) + fader_db
        signal *= (10.0 ** (level_db / 20.0)) * ratio / rms
        return np.clip(signal, -1.0, 1.0).astype(np.float32)

    def close(self) -> None:
        pass
