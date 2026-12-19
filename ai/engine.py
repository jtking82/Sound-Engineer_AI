"""The assistant: modes, suggestions, approvals, automatic moves and the change log.

Modes, shown as a three-way switch on the dashboard:

* Monitor - only shows what it hears. Never touches the console.
* Suggest - proposes changes; nothing happens until a person taps Approve.
* Auto    - makes the changes itself, within the safety limits in Settings.

"Hands off" always works: it returns to Monitor and clears every suggestion.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from audio.bands import BAND_NAMES, OCTAVE_CENTERS, AudioFrame, average_frames
from mixer import scales
from mixer.targets import EQ_BANDS, MixTarget, main_target, stream_target

from .advisor import Advisor, EqBandView, MixerView, Proposal, Settings

log = logging.getLogger(__name__)


class Mode(str, Enum):
    MONITOR = "monitor"
    SUGGEST = "suggest"
    AUTO = "auto"


class EngineError(RuntimeError):
    """An action a person asked for could not be done (shown on the dashboard)."""


@dataclass
class Suggestion:
    id: str
    proposal: Proposal
    created: float


def _db_for(address: str, value) -> float:
    """Convert a console value to dB, rounded to the console's own resolution
    (faders to 0.1 dB, EQ gain to 0.25 dB) so float noise never looks like a change."""
    if address.endswith("/mix/fader"):
        return round(scales.fader_to_db(value), 1) + 0.0
    return round(scales.eq_gain_to_db(value) * 4.0) / 4.0 + 0.0


def _value_for(address: str, db: float) -> float:
    if address.endswith("/mix/fader"):
        return scales.db_to_fader(db)
    return scales.db_to_eq_gain(db)


class AssistantEngine:
    def __init__(self, client, settings: Settings | None = None, *,
                 stream_matrix: int = 1, log_path: str | Path | None = None,
                 clock=time.time):
        self.client = client
        self.settings = settings or Settings()
        self.advisor = Advisor(self.settings)
        self.main = main_target()
        self.stream = stream_target(stream_matrix)
        self.clock = clock
        self.log_path = Path(log_path) if log_path else None

        self.mode = Mode.MONITOR
        self.status = "Starting up"
        self.source_name = ""
        self._lock = threading.RLock()
        self._frames: deque[AudioFrame] = deque()
        self._last_frame: AudioFrame | None = None
        self._last_average: AudioFrame | None = None
        self._deviations: dict[int, float] = {}
        self._suggestions: dict[str, Suggestion] = {}   # by proposal key
        self._notices: list[Proposal] = []
        self._log: deque[dict] = deque(maxlen=200)
        self._baseline: dict[str, float] = {}           # address -> dB at the starting point
        self._known: dict[str, float] = {}              # address -> last dB we know of
        self._override_until: dict[str, float] = {}
        self._last_auto: dict[str, float] = {}
        self._snoozed: dict[str, float] = {}
        self._settle_until = 0.0

        client.add_listener(self._on_console_change)

    # ------------------------------------------------------------ addresses
    def _addresses(self, target: MixTarget) -> list[str]:
        addresses = [target.fader, target.mute, target.eq_on]
        for band in range(1, EQ_BANDS + 1):
            addresses += [target.eq(band, p) for p in ("type", "f", "g", "q")]
        return addresses

    def _managed(self, target: MixTarget) -> list[str]:
        """Addresses the assistant may change (and so tracks a starting point for)."""
        return [target.fader] + [target.eq(b, "g") for b in range(1, EQ_BANDS + 1)]

    # --------------------------------------------------------- mixer state
    def refresh_mixer(self, timeout: float = 0.5) -> bool:
        """Read every parameter the app uses from the console. Returns True if
        the console answered. The first successful read sets the starting point."""
        answered = False
        for target in (self.main, self.stream):
            for address in self._addresses(target):
                try:
                    self.client.query(address, timeout=timeout)
                    answered = True
                except Exception:
                    if not answered:
                        return False  # no console: don't wait on every address
        with self._lock:
            for target in (self.main, self.stream):
                for address in self._managed(target):
                    value = self.client.cached(address)
                    if value is None:
                        continue
                    db = _db_for(address, value)
                    self._known[address] = db
                    self._baseline.setdefault(address, db)
        return answered

    def mixer_view(self, target: MixTarget) -> MixerView | None:
        cached = self.client.cached
        fader = cached(target.fader)
        if fader is None:
            return None
        bands = []
        for band in range(1, EQ_BANDS + 1):
            f, g, q, typ = (cached(target.eq(band, p)) for p in ("f", "g", "q", "type"))
            if None in (f, g, q, typ):
                continue
            gain_address = target.eq(band, "g")
            bands.append(EqBandView(band, scales.eq_freq_to_hz(f), _db_for(gain_address, g),
                                    scales.eq_q_to_value(q), int(typ), gain_address))
        return MixerView(target.key, target.label, _db_for(target.fader, fader), target.fader,
                         bool(cached(target.mute, 1)), bool(cached(target.eq_on, 1)),
                         tuple(bands))

    # -------------------------------------------------------- audio frames
    def process(self, frame: AudioFrame) -> None:
        """Called for every analysed block of room audio."""
        with self._lock:
            now = self.clock()
            self._last_frame = frame
            if now < self._settle_until:
                self._frames.clear()
                self.status = "Listening after a change"
                return

            self._frames.append(frame)
            while self._frames and frame.timestamp - self._frames[0].timestamp > self.settings.averaging_s:
                self._frames.popleft()
            span = frame.timestamp - self._frames[0].timestamp
            if span < self.settings.averaging_s * 0.5:
                self.status = "Listening"
                return

            average = average_frames(list(self._frames))
            self._last_average = average
            assessment = self.advisor.evaluate(average, self.mixer_view(self.main), self._baseline)
            self._deviations = assessment.deviations
            self.status = assessment.status

            self._snoozed = {k: t for k, t in self._snoozed.items() if t > now}
            notices, actions = [], []
            for proposal in assessment.proposals:
                if proposal.key in self._snoozed:
                    continue
                if proposal.actionable and self._override_until.get(proposal.address, 0) > now:
                    continue  # a person changed this recently: leave it alone
                (actions if proposal.actionable else notices).append(proposal)
            self._notices = notices

            current = {p.key for p in actions}
            for key in list(self._suggestions):
                if key not in current:
                    del self._suggestions[key]
            for proposal in actions:
                existing = self._suggestions.get(proposal.key)
                if existing:
                    existing.proposal = proposal
                else:
                    self._suggestions[proposal.key] = Suggestion(uuid.uuid4().hex[:8], proposal, now)

            if self.mode is Mode.AUTO:
                for proposal in actions:
                    if now - self._last_auto.get(proposal.address, 0.0) >= self.settings.auto_interval_s:
                        self._apply(proposal, by="Auto")
                        break  # one move at a time, then listen again

    # ------------------------------------------------------------- actions
    def _apply(self, proposal: Proposal, by: str) -> None:
        if not self.client.connected:
            raise EngineError("Not connected to the X32, so nothing was changed.")
        self.client.set(proposal.address, _value_for(proposal.address, proposal.new_db))
        now = self.clock()
        self._known[proposal.address] = proposal.new_db
        self._last_auto[proposal.address] = now
        self._settle_until = now + self.settings.settle_s
        self._frames.clear()
        self._suggestions.pop(proposal.key, None)
        self._record(by, proposal.title, proposal.detail, proposal.address,
                     proposal.current_db, proposal.new_db)

    def set_mode(self, mode: str | Mode) -> None:
        with self._lock:
            new = Mode(mode)
            if new is self.mode:
                return
            self.mode = new
            self._record("You", f"Mode changed to {new.value.title()}")

    def hands_off(self) -> None:
        with self._lock:
            self.mode = Mode.MONITOR
            self._suggestions.clear()
            self._record("You", "Hands off: switched to Monitor",
                         "The assistant will not change anything until a mode is chosen again.")

    def approve(self, suggestion_id: str) -> None:
        with self._lock:
            if self.mode is Mode.MONITOR:
                raise EngineError("Switch to Suggest or Auto to approve changes.")
            suggestion = next((s for s in self._suggestions.values() if s.id == suggestion_id), None)
            if suggestion is None:
                raise EngineError("That suggestion is no longer needed.")
            proposal = suggestion.proposal
            known = self._known.get(proposal.address, proposal.current_db)
            if abs(known - proposal.current_db) > 0.3:
                raise EngineError("The mix changed since this suggestion. Wait for a fresh one.")
            self._apply(proposal, by="Approved")

    def dismiss(self, suggestion_id: str) -> None:
        with self._lock:
            for key, suggestion in list(self._suggestions.items()):
                if suggestion.id == suggestion_id:
                    del self._suggestions[key]
                    self._snoozed[key] = self.clock() + self.settings.dismiss_snooze_s
                    return

    def set_level_target(self) -> float:
        """Use the room's current level as the level to aim for."""
        with self._lock:
            if self._last_average is None:
                raise EngineError("Still listening. Try again in a few seconds.")
            if self._last_average.level_db < self.settings.silence_db:
                raise EngineError("The room is too quiet to set a level target.")
            target = round(self._last_average.level_db * 2) / 2
            self.settings.target_level_db = target
            self._record("You", "Set the room level target",
                         f"Aiming for the current level ({target:.1f} dB on the room mic).")
            return target

    def clear_level_target(self) -> None:
        with self._lock:
            self.settings.target_level_db = None
            self._record("You", "Stopped managing the room level")

    def new_starting_point(self) -> None:
        """Treat the mix as it is now as the point the limits are measured from."""
        with self._lock:
            self._baseline = dict(self._known)
            self._record("You", "Set the current mix as the starting point")

    def undo_all(self) -> int:
        """Put every control the assistant manages back to its starting point."""
        with self._lock:
            if not self.client.connected:
                raise EngineError("Not connected to the X32, so nothing was changed.")
            changed = 0
            for address, base in self._baseline.items():
                known = self._known.get(address)
                if known is None or abs(known - base) < 0.1:
                    continue
                self.client.set(address, _value_for(address, base))
                self._known[address] = base
                changed += 1
            self.mode = Mode.MONITOR
            self._suggestions.clear()
            self._settle_until = self.clock() + self.settings.settle_s
            self._record("You", "Undid all changes and switched to Monitor",
                         f"{changed} control{'s' if changed != 1 else ''} put back to the starting point.")
            return changed

    # --------------------------------------------------- console changes
    def _on_console_change(self, address: str, args: tuple) -> None:
        """A change made on the desk or in another app (such as X32-Mix)."""
        if not args or not isinstance(args[0], (int, float)):
            return
        managed = self._managed(self.main) + self._managed(self.stream)
        if address not in managed:
            return
        db = _db_for(address, args[0])
        with self._lock:
            previous = self._known.get(address)
            self._known[address] = db
            if previous is not None and abs(previous - db) < 0.05:
                return
            # The person's setting becomes the new starting point for this control.
            self._baseline[address] = db
            self._override_until[address] = self.clock() + self.settings.human_override_s
            for key, suggestion in list(self._suggestions.items()):
                if suggestion.proposal.address == address:
                    del self._suggestions[key]
            self._record("Console / iPad", f"{self._describe(address)} changed",
                         f"Leaving it alone for {self.settings.human_override_s / 60:.0f} minutes.",
                         address, previous, db)

    # -------------------------------------------------------------- output
    def _describe(self, address: str) -> str:
        for target in (self.main, self.stream):
            if address == target.fader:
                return f"{target.label} fader"
            for band in range(1, EQ_BANDS + 1):
                if address == target.eq(band, "g"):
                    return f"{target.label} EQ band {band}"
        return address

    def _record(self, by: str, title: str, detail: str = "", address: str | None = None,
                from_db: float | None = None, to_db: float | None = None) -> None:
        entry = {"time": self.clock(), "by": by, "title": title, "detail": detail,
                 "control": self._describe(address) if address else None,
                 "from_db": from_db, "to_db": to_db}
        self._log.append(entry)
        log.info("%s: %s %s", by, title, detail)
        if self.log_path:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry) + "\n")
            except OSError as error:
                log.warning("Could not write the change log: %s", error)

    def _mix_state(self, target: MixTarget) -> dict | None:
        view = self.mixer_view(target)
        if view is None:
            return None
        base = self._baseline
        return {
            "label": view.label,
            "fader_db": round(view.fader_db, 1),
            "fader_change_db": round(view.fader_db - base.get(view.fader_address, view.fader_db), 2),
            "on": view.on,
            "eq_on": view.eq_on,
            "eq": [{"band": b.band, "hz": round(b.freq_hz), "gain_db": round(b.gain_db, 2),
                    "change_db": round(b.gain_db - base.get(b.address, b.gain_db), 2),
                    "type": b.type} for b in view.eq],
        }

    def state(self) -> dict:
        with self._lock:
            frame = self._last_average or self._last_frame
            bands = []
            if frame:
                for hz, db in zip(OCTAVE_CENTERS, frame.bands_db):
                    bands.append({"hz": hz, "name": BAND_NAMES[hz], "db": round(db, 1),
                                  "deviation_db": self._deviations.get(hz)})
            return {
                "mode": self.mode.value,
                "status": self.status,
                "source": self.source_name,
                "x32": {"connected": bool(self.client.connected),
                        "host": getattr(self.client, "host", None)},
                "level": None if frame is None else {
                    "db": round(frame.level_db, 1), "peak_db": round(frame.peak_db, 1),
                    "clipping": frame.clip_fraction > self.settings.clip_fraction_limit},
                "target_level_db": self.settings.target_level_db,
                "level_tolerance_db": self.settings.level_tolerance_db,
                "band_tolerance_db": self.settings.band_tolerance_db,
                "bands": bands,
                "suggestions": [{"id": s.id, "kind": s.proposal.kind, "title": s.proposal.title,
                                 "detail": s.proposal.detail, "target": s.proposal.target,
                                 "change_db": s.proposal.change_db}
                                for s in self._suggestions.values()],
                "notices": [{"title": n.title, "detail": n.detail, "severity": n.severity}
                            for n in self._notices],
                "mix": {"main": self._mix_state(self.main), "stream": self._mix_state(self.stream)},
                "log": list(reversed(self._log))[:40],
                "limits": self.settings.limits(),
            }
