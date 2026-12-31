"""Turns room measurements into plain-language, explainable suggestions.

The advisor looks only at what the room microphone hears. It does not talk
to the console: it says *what* sounds wrong and *roughly how much* to
change; the engine decides whether that can be done and the safety guard
decides how far it may go.

How it decides
--------------
1. Band levels are averaged over about 30 seconds so a drum hit, a loud word
   or one loud bar does not trigger anything.
2. Each octave band is compared with a target curve. To make this
   independent of overall volume, everything is measured relative to the
   median band.
3. A band must be off by more than the tolerance for a sustained time
   before it is reported, and it stays reported until it is clearly back
   (hysteresis), so suggestions do not flicker. No tone advice is given
   until a full averaging window has been heard.

The default target curve is that of a live mix (more low end and a softer top
than pink noise) heard through a measurement microphone. It has NOT been tuned
on your room; expect to adjust the ``target_db`` or tolerance settings after
testing with the real microphone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from audio.bands import BAND_CENTERS, LevelFrame

# Wanted level of each band relative to the others, in dB (63 Hz .. 8 kHz).
TARGET_DB = [3.0, 3.0, 2.0, 1.0, 0.0, -2.0, -4.5, -8.0]

# What it sounds like when a band has too much / too little energy.
TOO_MUCH = {
    63: "Rumbly", 125: "Boomy", 250: "Muddy", 500: "Boxy",
    1000: "Honky", 2000: "Harsh", 4000: "Piercing", 8000: "Hissy",
}
TOO_LITTLE = {
    63: "Thin", 125: "Thin", 250: "Hollow", 500: "Hollow",
    1000: "Distant", 2000: "Dull", 4000: "Dull", 8000: "Dull",
}
BOOST_BANDS = {125, 250, 500, 1000, 2000, 4000}  # edge bands: cut only


def hz_text(hz: int) -> str:
    return f"{hz / 1000:g} kHz" if hz >= 1000 else f"{hz} Hz"


@dataclass
class Suggestion:
    id: str
    kind: str  # "eq", "level", "warning" or "info"
    severity: str  # "info", "notice" or "warning"
    title: str
    detail: str
    target: str = "main"
    param: Optional[str] = None  # "eq" or "fader" when a console change is proposed
    centre_hz: Optional[int] = None
    delta_db: float = 0.0  # wanted change, before safety limits


@dataclass
class BandReading:
    hz: int
    level_db: float
    dev_db: float
    state: str  # "ok", "high" or "low"


@dataclass
class Analysis:
    bands: list[BandReading] = field(default_factory=list)
    level_db: Optional[float] = None  # A-weighted, SPL if calibrated
    signal: str = "none"  # "none", "silent", "ok" or "clipping"
    settled: bool = False  # heard enough audio to judge the room fairly


class Advisor:
    def __init__(
        self,
        tolerance_db: float = 6.0,
        persist_s: float = 20.0,
        slow_s: float = 15.0,
        level_limit_db: Optional[float] = None,
        spl_offset_db: float = 0.0,
        silence_dbfs: float = -60.0,
        max_eq_suggestions: int = 2,
        target_db: Optional[list[float]] = None,
    ) -> None:
        self.tolerance_db = tolerance_db
        self.persist_s = persist_s
        self.slow_s = slow_s
        self.level_limit_db = level_limit_db
        self.spl_offset_db = spl_offset_db
        self.silence_dbfs = silence_dbfs
        self.max_eq_suggestions = max_eq_suggestions
        self.target_db = list(target_db or TARGET_DB)

        self._slow: Optional[np.ndarray] = None
        self._last_t: Optional[float] = None
        self._since: dict[str, float] = {}
        self._active: dict[str, bool] = {}
        self._clip_until = 0.0
        self._heard_since: Optional[float] = None
        self.analysis = Analysis()

    # ------------------------------------------------------------------ public

    def update(self, frame: LevelFrame, now: float) -> list[Suggestion]:
        dt = 0.1 if self._last_t is None else min(max(now - self._last_t, 0.0), 2.0)
        self._last_t = now
        out: list[Suggestion] = []

        if frame.clipped:
            self._clip_until = now + 10.0
        clipping = now < self._clip_until

        if frame.rms_dbfs < self.silence_dbfs:
            self._slow = None
            self._heard_since = None
            self._since.clear()
            self._active.clear()
            self.analysis = Analysis(signal="silent")
            out.append(Suggestion(
                "silent", "info", "info", "No sound heard",
                "The microphone is not picking anything up. If the band is playing, "
                "check the microphone, its cable and the selected input.",
            ))
            return out

        if self._heard_since is None:
            self._heard_since = now
        # Wait for a full averaging window too, so a few seconds are never "the room".
        settled = now - self._heard_since >= max(self.persist_s, 2.0 * self.slow_s)

        bands_power = np.array([10.0 ** (db / 10.0) for db in frame.bands_db])
        if self._slow is None:
            self._slow = bands_power
        else:
            alpha = 1.0 - math.exp(-dt / self.slow_s)
            # While warming up, a plain running mean: otherwise the first frame
            # (perhaps one loud hit) would outweigh everything after it.
            heard = now - self._heard_since + dt
            if heard > 0.0:
                alpha = max(alpha, dt / heard)
            self._slow = self._slow + alpha * (bands_power - self._slow)
        levels = 10.0 * np.log10(np.maximum(self._slow, 1e-12))

        rel = levels - np.array(self.target_db)
        dev = rel - float(np.median(rel))

        readings = []
        for i, centre in enumerate(BAND_CENTERS):
            if dev[i] > self.tolerance_db:
                state = "high"
            elif dev[i] < -(self.tolerance_db + 2.0):
                state = "low"
            else:
                state = "ok"
            readings.append(BandReading(centre, float(levels[i]), float(dev[i]), state))

        level_db = frame.a_weighted_dbfs + self.spl_offset_db
        self.analysis = Analysis(
            bands=readings,
            level_db=level_db,
            signal="clipping" if clipping else "ok",
            settled=settled,
        )

        if clipping:
            out.append(Suggestion(
                "clip", "warning", "warning", "The microphone is overloaded",
                "The room microphone is clipping, so its readings can't be trusted and "
                "automatic changes are paused. Turn the microphone input down or move it "
                "further from the speakers.",
            ))
            return out

        # Loudness
        if self.level_limit_db is not None:
            over = level_db - self.level_limit_db
            if self._persisted("level", over > 0.0, over < -2.0, now, persist=3.0):
                out.append(Suggestion(
                    "level", "level", "warning", "Too loud",
                    f"The room is at about {level_db:.0f} dB, above the {self.level_limit_db:.0f} dB "
                    f"limit. Suggest turning the main mix down.",
                    param="fader", delta_db=-2.0 if over >= 6.0 else -1.0,
                ))

        # Tone
        eq: list[tuple[float, Suggestion]] = []
        for i, centre in enumerate(BAND_CENTERS):
            d = float(dev[i])
            hz = hz_text(centre)
            if self._persisted(f"cut{centre}", d > self.tolerance_db,
                               d < self.tolerance_db - 1.5, now, report=settled):
                amount = min(max(d - self.tolerance_db * 0.5, 1.0), 2.0)
                eq.append((d, Suggestion(
                    f"eq:{centre}:cut", "eq", "notice",
                    f"{TOO_MUCH[centre]}: too much around {hz}",
                    f"The room is about {d:.0f} dB louder than expected around {hz}. "
                    f"Suggest cutting {hz} on the main mix.",
                    param="eq", centre_hz=centre, delta_db=-round(amount * 2) / 2,
                )))
            elif centre in BOOST_BANDS and self._persisted(
                f"boost{centre}", d < -(self.tolerance_db + 2.0),
                d > -(self.tolerance_db + 2.0) + 1.5, now, report=settled,
            ):
                eq.append((-d, Suggestion(
                    f"eq:{centre}:boost", "eq", "notice",
                    f"{TOO_LITTLE[centre]}: not enough around {hz}",
                    f"The room is about {-d:.0f} dB quieter than expected around {hz}. "
                    f"Suggest a small boost at {hz} on the main mix.",
                    param="eq", centre_hz=centre, delta_db=1.0,
                )))
        eq.sort(key=lambda pair: pair[0], reverse=True)
        out.extend(s for _, s in eq[: self.max_eq_suggestions])
        return out

    # ------------------------------------------------------------------ internals

    def _persisted(
        self, key: str, trigger: bool, release: bool, now: float,
        persist: Optional[float] = None, report: bool = True,
    ) -> bool:
        """True once `trigger` has held for the persistence time, until `release`.

        While `report` is False the time is counted but nothing is reported.
        """
        need = self.persist_s if persist is None else persist
        if self._active.get(key):
            if release:
                self._active[key] = False
                self._since.pop(key, None)
            return self._active.get(key, False)
        if trigger:
            started = self._since.setdefault(key, now)
            if report and now - started >= need:
                self._active[key] = True
                return True
        else:
            self._since.pop(key, None)
        return False
