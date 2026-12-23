"""A pretend sanctuary, for development and demos without hardware.

``SimulatedRoom`` links the simulated console to the synthetic microphone
signal: it watches the console's main-mix EQ and fader and tells the signal
source how the room would sound as a result. That closes the loop, so you
can watch the app notice a problem, cut it, and stop.
"""

from __future__ import annotations

import math
import threading

from audio.bands import BAND_CENTERS
from audio.sources import SyntheticSource
from mixer.x32_simulator import X32Simulator
from mixer.x32_values import eq_freq_to_hz, eq_gain_to_db, fader_to_db

# How far a peaking band's effect reaches, in octaves (roughly Q = 2).
BELL_WIDTH_OCTAVES = 0.6


def band_corrections(state: dict, base: str = "/main/st") -> list[float]:
    """Per-octave-band dB change produced by the console's EQ on one mix."""
    if not state.get(f"{base}/eq/on", 1):
        return [0.0] * len(BAND_CENTERS)
    out = [0.0] * len(BAND_CENTERS)
    for band in range(1, 7):
        g = state.get(f"{base}/eq/{band}/g")
        f = state.get(f"{base}/eq/{band}/f")
        if g is None or f is None:
            continue
        gain_db, freq = eq_gain_to_db(g), eq_freq_to_hz(f)
        for i, centre in enumerate(BAND_CENTERS):
            octaves = math.log2(centre / freq)
            out[i] += gain_db * math.exp(-((octaves / BELL_WIDTH_OCTAVES) ** 2))
    return out


class SimulatedRoom:
    def __init__(self, console: X32Simulator, source: SyntheticSource, interval: float = 0.2):
        self.console = console
        self.source = source
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> "SimulatedRoom":
        self.update()
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)

    def update(self) -> None:
        with self.console._lock:
            state = dict(self.console.state)
        fader_db = fader_to_db(state.get("/main/st/mix/fader", 0.75))
        muted = not state.get("/main/st/mix/on", 1)
        self.source.set_room_response(
            band_corrections(state), level_offset_db=-90.0 if muted else fader_db
        )

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.update()
