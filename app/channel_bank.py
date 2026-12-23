"""Channel strips: what the Mixer page shows, and the controls it may use.

Reads come from the console's own values (kept fresh by ``/xremote``, so a
move made on the board or another device shows up here too). Writes are
checked here before anything is sent:

* nothing is written while Hands off is on,
* values are range-checked, and faders can never be pushed past a ceiling,
* preamp gain has its own lock, small steps, a limit on how far it may move,
  and a read-back to confirm the console accepted it,
* phantom power is deliberately not offered at all.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Optional

from ai.safety import Origin
from mixer import x32_channels as xc
from mixer import x32_meters as xm
from mixer.x32_values import eq_gain_to_db, fader_to_db

if TYPE_CHECKING:
    from app.engine import Engine

log = logging.getLogger(__name__)

GAIN_UNLOCK_SECONDS = 300.0
GAIN_MAX_STEP_DB = 3.0
GAIN_MAX_DRIFT_DB = 12.0
GAIN_CONFIRM_TOLERANCE_DB = 0.6
OVERVIEW_REFRESH_SECONDS = 30.0
DETAIL_REFRESH_SECONDS = 20.0

OVERVIEW_TAILS = ("config/name", "config/color", "config/source", "mix/fader", "mix/on", "mix/pan")
RTA_SOURCE = "/-prefs/rta/source"
RTA_POSITION = "/-prefs/rta/pos"


def rta_label(source: Optional[int]) -> str:
    if source is None:
        return "Not known yet"
    if source == 0:
        return "Nothing"
    if source == 1:
        return "Monitor"
    if 2 <= source <= 33:
        return f"Channel {source - 1}"
    if 34 <= source <= 41:
        return f"Aux {source - 33}"
    if 50 <= source <= 65:
        return f"Bus {source - 49}"
    if 66 <= source <= 71:
        return f"Matrix {source - 65}"
    if source == 72:
        return "Main L/R"
    if source == 73:
        return "Mono"
    return f"Source {source}"


def parse_rta_source(spec: str) -> int:
    """'main', 'mono', 'monitor', 'ch:5', 'bus:3', 'mtx:2' to the console's number."""
    spec = str(spec).strip().lower()
    fixed = {"none": 0, "monitor": 1, "main": 72, "mono": 73}
    if spec in fixed:
        return fixed[spec]
    kind, _, number = spec.partition(":")
    if number.isdigit():
        n = int(number)
        if kind == "ch" and 1 <= n <= 32:
            return 1 + n
        if kind == "bus" and 1 <= n <= 16:
            return 49 + n
        if kind == "mtx" and 1 <= n <= 6:
            return 65 + n
    raise xc.ParamError("That spectrum source does not exist.")


class ChannelBank:
    def __init__(self, engine: "Engine") -> None:
        self.engine = engine
        self._lock = threading.RLock()
        self._detail_fetched: dict[int, float] = {}
        self._fetching: set[int] = set()
        self._overview_at = 0.0
        self._gain_unlocked_until = 0.0
        self._gain_baseline: dict[int, float] = {}

    # ------------------------------------------------------------------ plumbing

    @property
    def client(self):
        return self.engine.client

    def _clock(self) -> float:
        return self.engine._clock()

    def _raw(self, address: str):
        return self.engine._raw(address)

    def _online(self) -> bool:
        client = self.client
        return bool(client and client.online)

    def _fetch(self, addresses: list[str]) -> None:
        client = self.client
        if client is None:
            return
        for address in addresses:
            if self.engine._stop.is_set():
                return
            try:
                reply = client.get(address, timeout=0.3)
            except (OSError, RuntimeError):  # network down, or the client was closed
                return
            if reply is None and not client.online:
                return  # the console isn't answering; don't wait on every address

    # ------------------------------------------------------------------ reading

    def refresh_overview(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._overview_at < OVERVIEW_REFRESH_SECONDS:
            return
        self._overview_at = now
        addresses = [a for a in xc.ROUTING_ADDRESSES] + list(xc.CHLINK_ADDRESSES)
        addresses += [f"{xc.ch(n)}/{tail}" for n in xc.CHANNELS for tail in OVERVIEW_TAILS]
        # While channel help borrows the analyser, a late reply could look like a person
        # choosing a spectrum; the listener knows the setting then anyway.
        if not self.engine.channel_help.listener.borrowing:
            addresses += [RTA_SOURCE, RTA_POSITION]
        self._fetch(addresses)

    def _detail_addresses(self, n: int) -> list[str]:
        base = xc.ch(n)
        addresses = [f"{base}/eq/on"]
        for band in xc.EQ_BANDS:
            addresses += [f"{base}/eq/{band}/{x}" for x in ("type", "f", "g", "q")]
        addresses += [f"{base}/dyn/{x}" for x in ("on", "thr", "ratio", "knee", "mgain", "attack", "release")]
        route = self._route(n)
        if route is not None:
            addresses.append(route.gain_address)
        return addresses

    def ensure_detail(self, n: int) -> None:
        """Start fetching a channel's EQ, compressor and preamp values if they are old or missing."""
        with self._lock:
            age = time.monotonic() - self._detail_fetched.get(n, -1e9)
            if n in self._fetching or age < DETAIL_REFRESH_SECONDS:
                return
            self._fetching.add(n)

        def work() -> None:
            try:
                self._fetch(self._detail_addresses(n))
            finally:
                with self._lock:
                    self._fetching.discard(n)
                    self._detail_fetched[n] = time.monotonic()

        self.engine.spawn(work)

    def _routing(self) -> dict[int, int]:
        routing = {}
        for block, address in enumerate(xc.ROUTING_ADDRESSES):
            raw = self._raw(address)
            if raw is not None:
                routing[block] = int(raw)
        return routing

    def _route(self, n: int) -> Optional[xc.PreampRoute]:
        source = self._raw(f"{xc.ch(n)}/config/source")
        return xc.preamp_route(None if source is None else int(source), self._routing())

    # ------------------------------------------------------------------ snapshots

    def overview(self) -> list[dict]:
        out = []
        for n in xc.CHANNELS:
            base = xc.ch(n)
            fader, on = self._raw(f"{base}/mix/fader"), self._raw(f"{base}/mix/on")
            pan, color = self._raw(f"{base}/mix/pan"), self._raw(f"{base}/config/color")
            name = self.client.cached(f"{base}/config/name") if self.client else None
            out.append({
                "n": n,
                "name": (name[0] if name else "") or "",
                "color": None if color is None else int(color),
                "fader_db": xc.decode_fader(fader),
                "muted": None if on is None else not bool(on),
                "pan": None if pan is None else round(xc.float_to_lin(pan, -100.0, 100.0)),
            })
        return out

    def _mix_info(self, key: str, label: str, base: str) -> dict:
        fader, on = self._raw(f"{base}/mix/fader"), self._raw(f"{base}/mix/on")
        return {"key": key, "label": label, "fader_db": xc.decode_fader(fader),
                "muted": None if on is None else not bool(on)}

    def preamp_info(self, n: int) -> dict:
        now = self._clock()
        route = self._route(n)
        unlocked = self.gain_unlocked(now)
        if route is None:
            known = self._raw(f"{xc.ch(n)}/config/source") is not None and bool(self._routing())
            return {
                "available": False, "unlocked": unlocked, "label": "", "index": None, "gain_db": None,
                "reason": ("This channel's input comes from a card, USB or user routing, so its "
                           "preamp gain can't be set from here." if known
                           else "Waiting for the console's input routing."),
            }
        raw = self._raw(route.gain_address)
        return {
            "available": True, "unlocked": unlocked, "label": route.label, "index": route.index,
            "gain_db": None if raw is None else round(xc.float_to_lin(raw, xc.GAIN_MIN_DB, xc.GAIN_MAX_DB), 1),
            "reason": "",
        }

    def detail(self, n: int) -> dict:
        self.ensure_detail(n)
        base = xc.ch(n)
        get = self._raw
        eq_on = get(f"{base}/eq/on")
        return {
            "n": n,
            "eq": {"on": None if eq_on is None else bool(eq_on),
                   "bands": [xc.decode_eq_band(get, base, b) for b in xc.EQ_BANDS]},
            "dyn": xc.decode_dynamics(get, base),
            "preamp": self.preamp_info(n),
        }

    def snapshot(self, selected: Optional[int] = None) -> dict:
        eng = self.engine
        source = self._raw(RTA_SOURCE)
        position = self._raw(RTA_POSITION)
        return {
            "online": self._online(),
            "channels": self.overview(),
            "mixes": [self._mix_info("main", "Main", eng.main.base),
                      self._mix_info("stream", f"Stream (matrix {eng.settings.stream_matrix})", eng.stream.base)],
            "detail": self.detail(selected) if selected in xc.CHANNELS else None,
            "gain_unlocked": self.gain_unlocked(self._clock()),
            "hands_off": eng.guard.hands_off,
            "rta": {"source": None if source is None else int(source), "label": rta_label(None if source is None else int(source)),
                    "post_eq": None if position is None else bool(position)},
            "fader_ceiling_db": eng.guard.limits.fader_abs_max_db,
            "listening": eng.channel_help.listener.state(self._clock()),
        }

    def live(self) -> dict:
        feed = self.engine.meters
        inputs = mixes = rta = None
        if feed is not None:
            inputs, mixes, rta = feed.frame(xm.INPUTS), feed.frame(xm.MIXES), feed.frame(xm.RTA)
        matrix = self.engine.settings.stream_matrix

        def level(frame, index):
            return None if frame is None or index >= len(frame) else round(xm.amp_to_db(frame[index]), 1)

        def reduction(frame, index):  # gain reduction is reported as a linear gain, 1.0 = none
            if frame is None or index >= len(frame):
                return None
            return round(max(0.0, -xm.amp_to_db(frame[index])), 1) if frame[index] < 0.999 else 0.0

        return {
            "receiving": feed is not None and feed.receiving,
            "inputs": [level(inputs, xm.INPUT_FIRST + i) for i in range(32)],
            "reduction": [reduction(inputs, xm.DYN_GR_FIRST + i) for i in range(32)],
            "main": [level(mixes, xm.MAIN_L), level(mixes, xm.MAIN_R)],
            "stream": level(mixes, xm.MATRIX_FIRST + matrix - 1),
            "rta": None if rta is None else [round(v, 1) for v in rta],
        }

    # ------------------------------------------------------------------ writing

    def _refuse_reason(self) -> Optional[str]:
        if self.engine.guard.hands_off:
            return "Hands off is on, so nothing will be changed."
        if not self._online():
            return "Can't reach the console right now."
        return None

    def set_param(self, target: str, n: Optional[int], param: str, value) -> tuple[bool, str]:
        reason = self._refuse_reason()
        if reason:
            return False, reason
        eng = self.engine
        ceiling = eng.guard.limits.fader_abs_max_db
        if target == "channel":
            if not isinstance(n, int) or isinstance(n, bool) or n not in xc.CHANNELS:
                return False, "That channel does not exist."
            if not xc.is_valid_param(param):
                return False, "That control does not exist."
            base, who = xc.ch(n), f"channel {n}"
        elif target in ("main", "stream"):
            if param not in xc.FADER_PARAMS:
                return False, "That control does not exist."
            mix = eng.main if target == "main" else eng.stream
            base, who = mix.base, ("the main mix" if target == "main" else "the stream mix")
        else:
            return False, "That mix does not exist."

        try:
            tail, osc_value = xc.encode(param, value, fader_ceiling_db=ceiling)
        except xc.ParamError as error:
            return False, str(error)
        address = base + tail
        if target == "channel" and (param == "eq_on" or param.startswith("eq")):
            # A person's EQ change here is a hand change, like one on the board. The
            # channel (and its partner) is held first, so Auto can't move it meanwhile.
            now = self._clock()
            with eng._lock:
                eng.channel_help.hand_change(n, now)
                self.client.set(address, osc_value)
                if tail.endswith("/g"):
                    eng.guard.manual_override(address, eq_gain_to_db(osc_value), osc_value, now)
                else:
                    eng.guard.manual_setting(address, osc_value, now)
        else:
            self.client.set(address, osc_value)

        if target in ("main", "stream") and param == "fader":
            now = self._clock()
            eng.guard.manual_override(address, fader_to_db(osc_value), osc_value, now)
        if param == "mute":
            name = (self.client.cached(f"{base}/config/name") or ("",))[0] if target == "channel" else ""
            label = f"{who}" + (f" ({name})" if name else "")
            eng._event(("Muted " if value else "Unmuted ") + label + ".", "person")
        return True, ""

    # ----- preamp gain

    def gain_unlocked(self, now: float) -> bool:
        return now < self._gain_unlocked_until

    def unlock_gain(self, on: bool) -> tuple[bool, str]:
        with self._lock:
            if on:
                if self.engine.guard.hands_off:
                    return False, "Hands off is on."
                self._gain_unlocked_until = self._clock() + GAIN_UNLOCK_SECONDS
                self.engine._event("Preamp gain unlocked for 5 minutes.", "warning")
            else:
                was = self.gain_unlocked(self._clock())
                self._gain_unlocked_until = 0.0
                self._gain_baseline.clear()
                if was:
                    self.engine._event("Preamp gain locked.", "info")
        return True, ""

    def nudge_gain(self, n: int, delta_db: float) -> tuple[bool, str]:
        reason = self._refuse_reason()
        if reason:
            return False, reason
        if not isinstance(n, int) or isinstance(n, bool) or n not in xc.CHANNELS:
            return False, "That channel does not exist."
        try:
            delta = xc._number(delta_db)
        except xc.ParamError as error:
            return False, str(error)
        if not 0.5 <= abs(delta) <= GAIN_MAX_STEP_DB:
            return False, f"Gain moves in steps of up to {GAIN_MAX_STEP_DB:g} dB."
        with self._lock:
            now = self._clock()
            if not self.gain_unlocked(now):
                return False, "Preamp gain is locked. Unlock it first."
            route = self._route(n)
            if route is None:
                return False, "This channel's preamp can't be set from here."
            current = self._raw(route.gain_address)
            if current is None:
                current = self.client.get_float(route.gain_address, timeout=0.6)
            if current is None:
                return False, "Can't read the preamp gain right now."
            current_db = xc.float_to_lin(current, xc.GAIN_MIN_DB, xc.GAIN_MAX_DB)
            start = self._gain_baseline.setdefault(route.index, current_db)
            lo = max(xc.GAIN_MIN_DB, min(start - GAIN_MAX_DRIFT_DB, current_db))
            hi = min(xc.GAIN_MAX_DB, max(start + GAIN_MAX_DRIFT_DB, current_db))
            new_db = min(max(current_db + delta, lo), hi)
            new_db = round(new_db / xc.GAIN_STEP_DB) * xc.GAIN_STEP_DB
            if abs(new_db - current_db) < 0.25:
                return False, (f"Limit reached: gain can only move {GAIN_MAX_DRIFT_DB:g} dB "
                               f"from where it started.")
            self._gain_unlocked_until = now + GAIN_UNLOCK_SECONDS  # using it keeps it unlocked
            self.client.set(route.gain_address, float(xc.lin_to_float(new_db, xc.GAIN_MIN_DB, xc.GAIN_MAX_DB)))

        confirmed = self.client.get_float(route.gain_address, timeout=0.6)
        name = (self.client.cached(f"{xc.ch(n)}/config/name") or ("",))[0]
        who = f"channel {n}" + (f" ({name})" if name else "")
        if confirmed is None or abs(
            xc.float_to_lin(confirmed, xc.GAIN_MIN_DB, xc.GAIN_MAX_DB) - new_db
        ) > GAIN_CONFIRM_TOLERANCE_DB:
            self.engine._event(
                f"The console did not confirm the gain change for {who}. Check it on the board.",
                "warning",
            )
            return False, "The console did not confirm the change. Check it on the board."
        verb = "Lowered" if new_db < current_db else "Raised"
        self.engine._event(
            f"{verb} the preamp gain for {who} by {abs(new_db - current_db):g} dB "
            f"(now {new_db:+g} dB, {route.label}).", "person",
        )
        return True, ""

    # ----- spectrum source

    def set_rta_source(self, spec: str) -> tuple[bool, str]:
        reason = self._refuse_reason()
        if reason:
            return False, reason
        try:
            number = parse_rta_source(spec)
        except xc.ParamError as error:
            return False, str(error)
        # First, so the listener can't move the analyser over the person's choice.
        self.engine.channel_help.listener.person_used_rta(self._clock())
        self.client.set(RTA_SOURCE, int(number))
        return True, ""

    def set_rta_position(self, post_eq: bool) -> tuple[bool, str]:
        reason = self._refuse_reason()
        if reason:
            return False, reason
        self.engine.channel_help.listener.person_used_rta(self._clock())
        self.client.set(RTA_POSITION, 1 if post_eq else 0)
        return True, ""
