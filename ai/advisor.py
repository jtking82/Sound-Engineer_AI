"""Turns what the room microphone hears into plain-English mix proposals.

This is deliberately rule-based and predictable: every proposal says what was
heard, what would change, and by how much. Safety limits are applied here, so
the same limits hold whether a volunteer approves a change or Auto makes it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from audio.bands import BAND_NAMES, DEFAULT_HOUSE_CURVE, OCTAVE_CENTERS, AudioFrame
from mixer import scales


@dataclass
class Settings:
    target_level_db: float | None = None   # room level to aim for (mic dBFS); None = don't manage level
    level_tolerance_db: float = 3.0        # how far off the level may be before acting
    band_tolerance_db: float = 4.0         # how far a band may stray from the curve before acting
    house_curve: dict[int, float] = field(default_factory=lambda: dict(DEFAULT_HOUSE_CURVE))
    silence_db: float = -55.0              # quieter than this = nothing playing, do nothing
    clip_fraction_limit: float = 0.0005    # mic overload threshold

    # Safety limits
    max_eq_cut_step_db: float = 1.5        # largest single EQ cut
    max_eq_boost_step_db: float = 1.0      # largest single EQ boost (boosts are riskier)
    max_fader_step_db: float = 1.0         # largest single fader move
    max_eq_change_db: float = 6.0          # total EQ change allowed from the starting point
    max_fader_change_db: float = 4.0       # total fader change allowed from the starting point
    eq_match_octaves: float = 0.75         # an EQ band must be this close to the problem frequency

    # Timing
    averaging_s: float = 6.0               # listen this long before judging
    settle_s: float = 4.0                  # after a change, wait this long before listening again
    auto_interval_s: float = 10.0          # Auto mode: at most one move per control this often
    human_override_s: float = 120.0        # leave a control alone this long after a person moves it
    dismiss_snooze_s: float = 90.0         # don't repeat a dismissed suggestion for this long

    def limits(self) -> dict:
        return {
            "max_eq_cut_step_db": self.max_eq_cut_step_db,
            "max_eq_boost_step_db": self.max_eq_boost_step_db,
            "max_fader_step_db": self.max_fader_step_db,
            "max_eq_change_db": self.max_eq_change_db,
            "max_fader_change_db": self.max_fader_change_db,
            "auto_interval_s": self.auto_interval_s,
            "human_override_s": self.human_override_s,
        }


@dataclass(frozen=True)
class EqBandView:
    band: int
    freq_hz: float
    gain_db: float
    q: float
    type: int
    address: str          # the gain address for this band


@dataclass(frozen=True)
class MixerView:
    """What the app knows about one mix target on the console right now."""
    target: str
    label: str
    fader_db: float
    fader_address: str
    on: bool
    eq_on: bool
    eq: tuple[EqBandView, ...]


@dataclass
class Proposal:
    key: str                     # stable identity, e.g. "main:eq:2"
    target: str
    kind: str                    # "fader", "eq" or "notice"
    title: str
    detail: str
    address: str | None = None
    current_db: float | None = None
    new_db: float | None = None
    severity: str = "info"       # "info" or "warning"

    @property
    def actionable(self) -> bool:
        return self.kind in ("fader", "eq") and self.address is not None

    @property
    def change_db(self) -> float | None:
        if self.current_db is None or self.new_db is None:
            return None
        return round(self.new_db - self.current_db, 2)


@dataclass
class Assessment:
    status: str
    proposals: list[Proposal]
    deviations: dict[int, float]   # band -> dB away from the target curve


def _quarter(db: float) -> float:
    return round(db * 4.0) / 4.0


def _fmt(db: float) -> str:
    text = f"{round(db, 1) + 0.0:+.1f} dB"
    return "0.0 dB" if text in ("+0.0 dB", "-0.0 dB") else text


class Advisor:
    def __init__(self, settings: Settings):
        self.settings = settings

    # ------------------------------------------------------------------
    def deviations(self, frame: AudioFrame) -> dict[int, float]:
        """How far each band is above (+) or below (-) the target curve.

        Both are compared against their own median, so only the balance matters
        and one very loud band doesn't make every other band look quiet.
        """
        measured = np.array(frame.bands_db)
        curve = np.array([self.settings.house_curve.get(hz, 0.0) for hz in OCTAVE_CENTERS])
        rel = (measured - np.median(measured)) - (curve - np.median(curve))
        return {hz: round(float(d), 1) for hz, d in zip(OCTAVE_CENTERS, rel)}

    def evaluate(self, frame: AudioFrame, mixer: MixerView | None,
                 baseline: dict[str, float]) -> Assessment:
        s = self.settings
        devs = self.deviations(frame)

        if frame.clip_fraction > s.clip_fraction_limit or frame.peak_db >= -0.1:
            return Assessment("Measurement mic is overloading", [Proposal(
                "notice:clipping", "main", "notice", "Measurement mic is overloading",
                "The room microphone's input is clipping, so readings can't be trusted. "
                "Turn down that microphone's input gain on the computer (not the X32). "
                "No changes will be made until this is fixed.", severity="warning")], devs)

        if frame.level_db < s.silence_db:
            return Assessment("Quiet: waiting for sound", [], devs)

        if mixer is None:
            return Assessment("Listening (not connected to the X32)", [], devs)

        if not mixer.on:
            return Assessment(f"{mixer.label} is muted", [Proposal(
                f"notice:{mixer.target}:muted", mixer.target, "notice",
                f"{mixer.label} is muted",
                "No suggestions while the mix is muted.")], devs)

        proposals: list[Proposal] = []
        level = self._level_proposal(frame, mixer, baseline)
        if level:
            proposals.append(level)
        proposals.extend(self._eq_proposals(devs, mixer, baseline))

        actions = [p for p in proposals if p.actionable]
        if not proposals:
            status = "Sounds balanced"
        elif actions:
            status = f"{len(actions)} suggestion{'s' if len(actions) != 1 else ''}"
        else:
            status = "Needs a look"
        return Assessment(status, proposals, devs)

    # ------------------------------------------------------------------
    def _limit(self, current: float, change: float, base: float, max_total: float,
               low: float, high: float) -> float:
        new = current + change
        new = min(max(new, base - max_total), base + max_total)
        return _quarter(min(max(new, low), high))

    def _level_proposal(self, frame: AudioFrame, mixer: MixerView,
                        baseline: dict[str, float]) -> Proposal | None:
        s = self.settings
        if s.target_level_db is None:
            return None
        diff = frame.level_db - s.target_level_db
        if abs(diff) <= s.level_tolerance_db:
            return None

        loud = diff > 0
        step = min(s.max_fader_step_db, max(0.5, abs(diff) / 2.0))
        base = baseline.get(mixer.fader_address, mixer.fader_db)
        new = self._limit(mixer.fader_db, -step if loud else step, base,
                          s.max_fader_change_db, -60.0, scales.FADER_MAX_DB)
        key = f"{mixer.target}:fader"
        word = "loud" if loud else "quiet"
        heard = f"The room is {abs(diff):.1f} dB {'louder' if loud else 'quieter'} than the target."

        if abs(new - mixer.fader_db) < 0.25:
            return Proposal(key, mixer.target, "notice", f"Room is too {word}",
                            f"{heard} The {mixer.label} fader has already moved "
                            f"{s.max_fader_change_db:.0f} dB, the most allowed. "
                            "Check the individual channels.", severity="warning")
        return Proposal(
            key, mixer.target, "fader", f"Room is too {word}",
            f"{heard} Turn the {mixer.label} fader {'down' if loud else 'up'} "
            f"{abs(new - mixer.fader_db):.1f} dB "
            f"({_fmt(mixer.fader_db)} to {_fmt(new)}).",
            address=mixer.fader_address, current_db=mixer.fader_db, new_db=new)

    def _find_eq_band(self, hz: int, mixer: MixerView) -> EqBandView | None:
        usable = [b for b in mixer.eq
                  if b.type in (2, 3)
                  or (b.type == 1 and hz <= 250)
                  or (b.type == 4 and hz >= 2000)]
        if not usable:
            return None
        best = min(usable, key=lambda b: abs(math.log2(b.freq_hz / hz)))
        if abs(math.log2(best.freq_hz / hz)) > self.settings.eq_match_octaves:
            return None
        return best

    def _eq_proposals(self, devs: dict[int, float], mixer: MixerView,
                      baseline: dict[str, float]) -> list[Proposal]:
        s = self.settings
        problems = sorted(((hz, d) for hz, d in devs.items() if abs(d) > s.band_tolerance_db),
                          key=lambda item: -abs(item[1]))
        proposals: list[Proposal] = []
        used_bands: set[int] = set()

        for hz, dev in problems[:3]:
            too_much = dev > 0
            name = BAND_NAMES[hz]
            label = f"{hz / 1000:g} kHz" if hz >= 1000 else f"{hz} Hz"
            heard = (f"There is {'too much' if too_much else 'too little'} {name} around "
                     f"{label} ({abs(dev):.1f} dB {'above' if too_much else 'below'} the target).")
            title = f"{'Too much' if too_much else 'Not enough'} {name.split(' (')[0]} ({label})"
            key = f"{mixer.target}:band:{hz}"

            if not mixer.eq_on:
                proposals.append(Proposal(key, mixer.target, "notice", title,
                                          f"{heard} The {mixer.label} EQ is switched off, "
                                          "so I can't adjust it."))
                continue

            band = self._find_eq_band(hz, mixer)
            if band is None:
                proposals.append(Proposal(key, mixer.target, "notice", title,
                                          f"{heard} No {mixer.label} EQ band is set near "
                                          f"{label}, so I can't fix this one. Check the "
                                          "channels, or set an EQ band near that frequency."))
                continue
            if band.band in used_bands:
                continue
            used_bands.add(band.band)

            max_step = s.max_eq_cut_step_db if too_much else s.max_eq_boost_step_db
            step = min(max_step, max(0.5, abs(dev) / 2.0))
            base = baseline.get(band.address, band.gain_db)
            new = self._limit(band.gain_db, -step if too_much else step, base,
                              s.max_eq_change_db, scales.EQ_GAIN_MIN_DB, scales.EQ_GAIN_MAX_DB)
            band_label = (f"{band.freq_hz / 1000:.1f} kHz" if band.freq_hz >= 1000
                          else f"{band.freq_hz:.0f} Hz")
            key = f"{mixer.target}:eq:{band.band}"

            if abs(new - band.gain_db) < 0.25:
                proposals.append(Proposal(
                    key, mixer.target, "notice", title,
                    f"{heard} {mixer.label} EQ band {band.band} ({band_label}) has already "
                    f"changed {s.max_eq_change_db:.0f} dB, the most allowed. "
                    "Check the individual channels.", severity="warning"))
                continue

            proposals.append(Proposal(
                key, mixer.target, "eq", title,
                f"{heard} {'Cut' if too_much else 'Boost'} {mixer.label} EQ band "
                f"{band.band} ({band_label}) by {abs(new - band.gain_db):.1f} dB "
                f"({_fmt(band.gain_db)} to {_fmt(new)}).",
                address=band.address, current_db=band.gain_db, new_db=new))
        return proposals
