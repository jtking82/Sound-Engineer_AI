"""Judges one channel's tonal balance from the console's analyser.

Each visit to a channel gives one analyser (RTA) reading. It is grouped into
the same octave bands the room advisor uses, averaged with earlier visits and
compared with the shape wanted for the instrument. As in ``ai/advisor.py``,
everything is measured relative to the median band, so level does not matter.
This module does not talk to the console.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from ai.advisor import BOOST_BANDS, TOO_LITTLE, TOO_MUCH
from ai.instruments import Instrument
from audio.bands import BAND_CENTERS
from mixer.x32_meters import RTA_FREQS

# Which analyser bins fall within half an octave either side of each centre.
_BAND_MASKS = [
    np.array([c / math.sqrt(2.0) <= f < c * math.sqrt(2.0) for f in RTA_FREQS])
    for c in BAND_CENTERS
]


@dataclass
class ChannelFinding:
    centre_hz: int
    delta_db: float  # wanted change, before safety limits
    word: str  # what it sounds like, e.g. "Boomy"
    dev_db: float  # how far the band is from the wanted shape


def _mean_db(db: np.ndarray, axis: Optional[int] = None) -> np.ndarray:
    """Average levels as power, not as decibels."""
    return 10.0 * np.log10(np.mean(10.0 ** (db / 10.0), axis=axis))


def group_rta(db: Sequence[float]) -> list[float]:
    """One level per entry of ``BAND_CENTERS`` from a reading per RTA bin."""
    levels = np.asarray(db, dtype=np.float64)
    return [float(_mean_db(levels[mask])) for mask in _BAND_MASKS]


class ChannelJudge:
    def __init__(
        self,
        silence_db: float = -65.0,
        tolerance_db: float = 4.0,
        visits_needed: int = 2,
        memory: int = 6,
    ) -> None:
        self.silence_db = silence_db
        self.tolerance_db = tolerance_db
        self.visits_needed = visits_needed
        self.memory = memory
        self._readings: dict[int, deque[list[float]]] = {}
        self._quiet: set[int] = set()

    def add(self, n: int, reading: list[float]) -> bool:
        """Store a grouped reading of channel ``n``. False if it was too quiet."""
        if max(reading) < self.silence_db:
            self._quiet.add(n)
            return False
        self._quiet.discard(n)
        self._readings.setdefault(n, deque(maxlen=self.memory)).append(list(reading))
        return True

    def quiet(self, n: int) -> bool:
        """Whether the last visit to channel ``n`` was quiet."""
        return n in self._quiet

    def finding(self, n: int, inst: Instrument) -> Optional[ChannelFinding]:
        """The one change worth making to channel ``n``, if any."""
        readings = self._readings.get(n, ())
        if len(readings) < max(self.visits_needed, 1):
            return None
        judged = [i for i, c in enumerate(BAND_CENTERS)
                  if inst.judge_from_hz <= c <= inst.judge_to_hz]
        if not judged:
            return None

        levels = _mean_db(np.array(readings), axis=0)[judged]
        target = np.array([inst.target_db.get(BAND_CENTERS[i], 0.0) for i in judged])
        dev = (levels - np.median(levels)) - (target - np.median(target))

        # Cuts come first. A hole that may not or need not be boosted must not
        # hide a band that has too much.
        found = [(BAND_CENTERS[i], float(d)) for i, d in zip(judged, dev)]
        cuts = [(c, d) for c, d in found if d > self.tolerance_db]
        if cuts:
            centre, d = max(cuts, key=lambda pair: pair[1])
            amount = min(max(d - self.tolerance_db / 2.0, 1.0), 2.0)
            return ChannelFinding(centre, -amount, TOO_MUCH[centre], d)
        boosts = [(c, d) for c, d in found
                  if d < -(self.tolerance_db + 2.0) and c in BOOST_BANDS]
        if boosts:
            centre, d = min(boosts, key=lambda pair: pair[1])
            return ChannelFinding(centre, 1.0, TOO_LITTLE[centre], d)
        return None

    def visits(self, n: int) -> int:
        """How many readings of channel ``n`` are stored."""
        return len(self._readings.get(n, ()))

    def forget(self, n: int) -> None:
        """Drop stored readings, after any change to that channel."""
        self._readings.pop(n, None)
