"""Channel strips: what the Mixer page shows, and the controls it may use.

Reads come from the console's own values (kept fresh by ``/xremote``, so a
move made on the board or another device shows up here too). Writes are
checked here before anything is sent:

* nothing is written while Hands off is on,
* values are range-checked, and faders can never be pushed past a ceiling,
* preamp gain has its own lock, small steps, a limit on how far it may move,
  and a read-back to confirm the console accepted it,
* phantom power is deliberately not offered at all.

A console can ignore a write without saying so, so each change from the Mixer
page is read back shortly afterwards and a refused one is reported.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Optional

from ai.safety import Origin, scope_of
from mixer import x32_channels as xc
from mixer import x32_meters as xm
from mixer.x32_values import eq_freq_to_hz, eq_gain_to_db, fader_to_db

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
BUS_OVERVIEW_TAILS = ("config/name", "config/color", "mix/fader", "mix/on")
DYN_TAILS = ("on", "thr", "ratio", "knee", "mgain", "attack", "release")
SEND_FLOOR_DB = -90.0  # a send at or below this feeds nothing
CHECK_AFTER_SECONDS = 0.3  # after the last write to a control
CHECK_TIMEOUT_SECONDS = 0.6
CHECK_TOLERANCE = 0.002  # faders, gains and the other values the page sends on a console step
# Half a console step, for the two the page can't put on one (101 positions each).
CHECK_HALF_STEPS = {"/dyn/release": 0.005, "/mix/pan": 0.005}
REFUSED_KEPT = 10
REFUSED_SHOWN_SECONDS = 60.0

CONTROL_NAMES = {
    "fader": "fader", "mute": "mute", "pan": "pan", "eq_on": "EQ switch", "dyn_on": "compressor switch",
    "dyn_thr": "compressor threshold", "dyn_ratio": "compressor ratio", "dyn_knee": "compressor knee",
    "dyn_mgain": "compressor makeup gain", "dyn_attack": "compressor attack",
    "dyn_release": "compressor release", "solo": "solo",
}
EQ_CONTROL_NAMES = {"f": "frequency", "g": "gain", "q": "width (Q)"}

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


def same_setting(address: str, sent, got) -> bool:
    """Whether the console's value is what was sent, within the console's resolution."""
    if isinstance(sent, int):
        return got == sent
    tolerance = xc.setting_tolerance(address)
    if tolerance <= 1e-4:  # not frequency, Q or low cut
        tolerance = next((t for tail, t in CHECK_HALF_STEPS.items() if address.endswith(tail)),
                         CHECK_TOLERANCE)
    try:
        return abs(float(got) - sent) <= tolerance + 1e-6  # floats travel as 32 bits
    except (TypeError, ValueError):
        return False


def control_name(param: str) -> str:
    if param in CONTROL_NAMES:
        return CONTROL_NAMES[param]
    band, _, kind = param[2:].partition("_")  # eq2_g
    return f"EQ band {band} {EQ_CONTROL_NAMES[kind]}"


def _signed_text(value: float, unit: str) -> str:
    value = round(value, 1) + 0.0  # no "-0.0"
    return f"{value:.1f}{unit}".replace("-", "\u2212")


def value_text(param: str, raw) -> str:
    """A raw console value in plain words, for the refused-change message."""
    if param == "mute":
        return "not muted" if raw else "muted"
    if param in ("eq_on", "dyn_on", "solo"):
        return "on" if raw else "off"
    if param == "fader":
        db = fader_to_db(raw)
        return "\u2212\u221e dB" if db <= -89.5 else _signed_text(db, " dB")
    if param == "pan":
        return _signed_text(xc.float_to_lin(raw, -100.0, 100.0), "")
    if param.endswith("_f"):
        return f"{eq_freq_to_hz(raw):.0f} Hz"
    if param.endswith("_g"):
        return _signed_text(eq_gain_to_db(raw), " dB")
    if param.endswith("_q"):
        return f"{xc.float_to_log(raw, 10.0, 0.3):.2f}"
    if param == "dyn_ratio":
        index = int(raw)
        return f"{xc.RATIOS[index]:g} to 1" if 0 <= index < len(xc.RATIOS) else str(index)
    if param == "dyn_thr":
        return _signed_text(xc.float_to_lin(raw, -60.0, 0.0), " dB")
    if param == "dyn_mgain":
        return _signed_text(xc.float_to_lin(raw, 0.0, 24.0), " dB")
    if param == "dyn_knee":
        return f"{xc.float_to_lin(raw, 0.0, 5.0):.0f}"
    if param == "dyn_attack":
        return f"{xc.float_to_lin(raw, 0.0, 120.0):.0f} ms"
    return f"{xc.float_to_log(raw, 5.0, 4000.0):.0f} ms"  # dyn_release


def log_value(param: str, raw):
    """A raw value for the session log: dB for faders and EQ gains, plain words otherwise."""
    if raw is None:
        return None
    if param == "fader":
        return round(fader_to_db(raw), 2)
    if param.endswith("_g"):
        return round(eq_gain_to_db(raw), 2)
    return value_text(param, raw)


class ChannelBank:
    def __init__(self, engine: "Engine") -> None:
        self.engine = engine
        self._lock = threading.RLock()
        self._detail_fetched: dict[int, float] = {}
        self._fetching: set[int] = set()
        self._extra_fetched: dict[tuple, float] = {}  # bus strips and sends, like the two above
        self._extra_fetching: set[tuple] = set()
        self._overview_at = 0.0
        self._gain_unlocked_until = 0.0
        self._gain_baseline: dict[int, float] = {}
        # Read-back checks, one per address. Its own lock: it is taken from the console's
        # receive thread and inside the engine lock; only the client's value cache is locked under it.
        self._check_lock = threading.Lock()
        self._checks: dict[str, dict] = {}
        self._refused: deque = deque(maxlen=REFUSED_KEPT)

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
        addresses += [f"{xc.bus(m)}/{tail}" for m in xc.BUSES for tail in BUS_OVERVIEW_TAILS]
        addresses += [xc.solo_address("channel", n) for n in xc.CHANNELS]
        addresses += [xc.solo_address("bus", m) for m in xc.BUSES]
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

    def _ensure(self, key: tuple, addresses: list[str]) -> None:
        """Like :meth:`ensure_detail`, for bus strips and sends."""
        with self._lock:
            age = time.monotonic() - self._extra_fetched.get(key, -1e9)
            if key in self._extra_fetching or age < DETAIL_REFRESH_SECONDS:
                return
            self._extra_fetching.add(key)

        def work() -> None:
            try:
                self._fetch(addresses)
            finally:
                with self._lock:
                    self._extra_fetching.discard(key)
                    self._extra_fetched[key] = time.monotonic()

        self.engine.spawn(work)

    def ensure_bus_detail(self, m: int) -> None:
        """A bus's EQ and compressor, and every channel's send to it."""
        base = xc.bus(m)
        addresses = [f"{base}/eq/on"]
        for band in xc.BUS_EQ_BANDS:
            addresses += [f"{base}/eq/{band}/{x}" for x in ("type", "f", "g", "q")]
        addresses += [f"{base}/dyn/{x}" for x in DYN_TAILS]
        for n in xc.CHANNELS:
            addresses += xc.send_addresses(n, m)
        self._ensure(("bus", m), addresses)

    def ensure_sends(self, n: int) -> None:
        """A channel's sends to every bus."""
        self._ensure(("sends", n), [a for m in xc.BUSES for a in xc.send_addresses(n, m)])

    def _feeds(self, n: int, m: int) -> bool:
        on, level = (self._raw(a) for a in xc.send_addresses(n, m))
        return bool(on) and level is not None and fader_to_db(level) > SEND_FLOOR_DB

    def _name(self, base: str) -> str:
        name = self.client.cached(f"{base}/config/name") if self.client else None
        return (name[0] if name else "") or ""

    def _switch(self, address: str) -> Optional[bool]:
        raw = self._raw(address)
        return None if raw is None else bool(raw)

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
                "solo": self._switch(xc.solo_address("channel", n)),
            })
        return out

    def buses(self) -> list[dict]:
        out = []
        for m in xc.BUSES:
            base = xc.bus(m)
            name, color = self._name(base), self._raw(f"{base}/config/color")
            on = self._raw(f"{base}/mix/on")
            out.append({
                "n": m,
                "name": name,
                "label": name or f"Bus {m}",
                "color": None if color is None else int(color),
                "fader_db": xc.decode_fader(self._raw(f"{base}/mix/fader")),
                "muted": None if on is None else not bool(on),
                "solo": self._switch(xc.solo_address("bus", m)),
            })
        return out

    def bus_detail(self, m: int) -> dict:
        self.ensure_bus_detail(m)
        base = xc.bus(m)
        return {
            "n": m,
            "eq": {"on": self._switch(f"{base}/eq/on"),
                   "bands": [xc.decode_eq_band(self._raw, base, b) for b in xc.BUS_EQ_BANDS]},
            "dyn": xc.decode_dynamics(self._raw, base),
            "members": [{"n": n, "label": self._name(xc.ch(n)) or f"Ch {n}"}
                        for n in xc.CHANNELS if self._feeds(n, m)],
        }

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
        self.ensure_sends(n)
        base = xc.ch(n)
        get = self._raw
        eq_on = get(f"{base}/eq/on")
        return {
            "n": n,
            "eq": {"on": None if eq_on is None else bool(eq_on),
                   "bands": [xc.decode_eq_band(get, base, b) for b in xc.EQ_BANDS]},
            "dyn": xc.decode_dynamics(get, base),
            "preamp": self.preamp_info(n),
            "goes_to": [{"n": m, "label": self._name(xc.bus(m)) or f"Bus {m}"}
                        for m in xc.BUSES if self._feeds(n, m)],
        }

    def snapshot(self, selected: Optional[int] = None, selected_bus: Optional[int] = None) -> dict:
        eng = self.engine
        source = self._raw(RTA_SOURCE)
        position = self._raw(RTA_POSITION)
        return {
            "online": self._online(),
            "channels": self.overview(),
            "mixes": [self._mix_info("main", "Main", eng.main.base),
                      self._mix_info("stream", f"Stream (matrix {eng.settings.stream_matrix})", eng.stream.base)],
            "detail": self.detail(selected) if selected in xc.CHANNELS else None,
            "buses": self.buses(),
            "bus_detail": self.bus_detail(selected_bus) if selected_bus in xc.BUSES else None,
            "gain_unlocked": self.gain_unlocked(self._clock()),
            "hands_off": eng.guard.hands_off,
            "rta": {"source": None if source is None else int(source), "label": rta_label(None if source is None else int(source)),
                    "post_eq": None if position is None else bool(position)},
            "fader_ceiling_db": eng.guard.limits.fader_abs_max_db,
            "listening": eng.channel_help.listener.state(self._clock()),
            "refused": [r for r in self.refused() if time.time() - r["time"] <= REFUSED_SHOWN_SECONDS],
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
            "buses": [level(mixes, xm.BUS_FIRST + i) for i in range(16)],
            "main": [level(mixes, xm.MAIN_L), level(mixes, xm.MAIN_R)],
            "stream": level(mixes, xm.MATRIX_FIRST + matrix - 1),
            "rta": None if rta is None else [round(v, 1) for v in rta],
        }

    # ------------------------------------------------------------------ checking writes

    def refused(self) -> list[dict]:
        """Recent changes the console did not take, newest first."""
        with self._check_lock:
            return list(self._refused)

    def checking(self, address: str) -> bool:
        """Whether a change to this control is still waiting to be read back."""
        with self._check_lock:
            check = self._checks.get(address)
            return check is not None and check["client"] is self.client

    def on_console_value(self, address: str) -> None:
        """A value arrived from the console. Before the read-back has asked, it is newer
        than our write (a person on the board), so that check is dropped.

        This runs before the guard sees the value, so a refusal is settled here first."""
        with self._check_lock:
            check = self._checks.get(address)
            if check is None:
                return
            if not check["asking"]:
                del self._checks[address]
                return
            reply = check["client"].cached(address)
            if reply and not same_setting(address, check["value"], reply[0]):
                self._settle_refused(address, check, reply[0])

    def _settle_refused(self, address: str, check: dict, board) -> None:
        """Tell the guard the console kept ``board``. Call with the check lock held.

        The read-back's reply reaches both the asking thread and the receive thread;
        whichever is first does this, before the guard can take it for a hand change.
        """
        if check.get("settled"):
            return
        check["settled"] = True
        guard = self.engine.guard
        try:
            raw = float(board)
        except (TypeError, ValueError):
            return
        db = None
        if address.endswith("/mix/fader"):
            db = fader_to_db(raw)
        elif "/eq/" in address and address.endswith("/g"):
            db = eq_gain_to_db(raw)
        # Only the last write of a sweep is checked. If the console no longer has the value
        # from before the sweep, it took an earlier one: that is the person's change.
        untouched = check["before"] is not None and same_setting(address, check["before"], board)
        before, ours = check.get("record", (None, None)) if untouched else (None, None)
        guard.note_refused(address, raw, db=db, before=before, ours=ours)
        if untouched and "hold" in check:
            guard.release_hold(scope_of(address), check["hold"][1], check["hold"][0])

    def _write_checked(self, address: str, value, param: str, label: str) -> dict:
        """Send a value and read it back once the control has settled."""
        client = self.client
        check = {"client": client, "value": value, "param": param, "label": label, "asking": False}
        with self._check_lock:
            earlier = self._checks.get(address)
            if earlier is not None:  # a sweep: keep what was there before it began
                check.update({k: earlier[k] for k in ("before", "hold", "record") if k in earlier})
            else:
                seen = client.cached(address)
                check["before"] = seen[0] if seen else None
            self._checks[address] = check  # replaces any earlier one: only the last value counts
        try:
            client.set(address, value)
        except BaseException:  # nothing was sent, so there is nothing to read back
            with self._check_lock:
                if self._checks.get(address) is check:
                    del self._checks[address]
            raise
        self.engine.spawn(self._check_write, address, check)
        return check

    def _keep_record(self, check: dict, address: str, before: tuple) -> None:
        """Keep the guard's record from before this write was noted, in case it is refused."""
        after = self.engine.guard.record(address)
        with self._check_lock:
            if "record" in check:
                before = check["record"][0]
            check["record"] = (before, after)

    def _hand_move_mix(self, check: dict, address: str, db: float, raw: float) -> None:
        """A Main or Stream fader moved here holds that mix, unless the board refuses it."""
        guard, scope = self.engine.guard, scope_of(address)
        before, record = guard.held_until(scope), guard.record(address)
        guard.manual_override(address, db, raw, self._clock())
        self._keep_record(check, address, record)
        with self._check_lock:
            if "hold" in check:
                before = check["hold"][0]
            check["hold"] = (before, guard.held_until(scope))

    def _check_write(self, address: str, check: dict) -> None:
        if self.engine._stop.wait(CHECK_AFTER_SECONDS):
            return
        with self._check_lock:
            if self._checks.get(address) is not check or check["client"] is not self.client:
                return
            check["asking"] = True  # from here on, a value for this address is the answer
        try:
            reply = check["client"].get(address, timeout=CHECK_TIMEOUT_SECONDS)
        except (OSError, RuntimeError):
            reply = None
        with self._check_lock:
            if self._checks.get(address) is not check:  # written again while we were asking
                return
            del self._checks[address]
            refused = bool(reply) and not same_setting(address, check["value"], reply[0])
            if refused:
                self._settle_refused(address, check, reply[0])
        if not reply:
            log.info("No answer when checking %s", address)
            return
        if not refused:
            return
        entry = {"address": address, "label": check["label"],
                 "asked": value_text(check["param"], check["value"]),
                 "board": value_text(check["param"], reply[0]), "time": time.time()}
        with self._check_lock:
            self._refused.appendleft(entry)
        self.engine.session_log.record("refused", **{k: entry[k] for k in ("address", "label", "asked", "board")})
        self.engine._event(
            f"The board didn't take a change to {entry['label']} "
            f"(asked {entry['asked']}, board has {entry['board']}).", "warning",
        )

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
        if param == "solo":
            return self._set_solo(target, n, value)
        if target == "bus":
            return self._set_bus_param(n, param, value)
        eng = self.engine
        ceiling = eng.guard.limits.fader_abs_max_db
        if target == "channel":
            if not isinstance(n, int) or isinstance(n, bool) or n not in xc.CHANNELS:
                return False, "That channel does not exist."
            if not xc.is_valid_param(param):
                return False, "That control does not exist."
            base, who, short = xc.ch(n), f"channel {n}", f"Ch {n}"
        elif target in ("main", "stream"):
            if param not in xc.FADER_PARAMS:
                return False, "That control does not exist."
            mix = eng.main if target == "main" else eng.stream
            base, who = mix.base, ("the main mix" if target == "main" else "the stream mix")
            short = "Main" if target == "main" else "Stream"
        else:
            return False, "That mix does not exist."

        try:
            tail, osc_value = xc.encode(param, value, fader_ceiling_db=ceiling)
        except xc.ParamError as error:
            return False, str(error)
        address = base + tail
        label = f"{short} {control_name(param)}"
        before = self._raw(address)
        if target == "channel" and (param == "eq_on" or param.startswith("eq")):
            # A person's EQ change here is a hand change, like one on the board. The
            # channel (and its partner) is held first, so Auto can't move it meanwhile.
            now = self._clock()
            with eng._lock:
                eng.channel_help.hand_change(n, now)
                check = self._write_checked(address, osc_value, param, label)
                record = eng.guard.record(address)
                if tail.endswith("/g"):
                    eng.guard.manual_override(address, eq_gain_to_db(osc_value), osc_value, now)
                else:
                    eng.guard.manual_setting(address, osc_value, now)
                self._keep_record(check, address, record)
        else:
            check = self._write_checked(address, osc_value, param, label)
        self._record_change(address, label, param, before, osc_value)

        if target in ("main", "stream") and param == "fader":
            self._hand_move_mix(check, address, fader_to_db(osc_value), osc_value)
        if param == "mute":
            name = (self.client.cached(f"{base}/config/name") or ("",))[0] if target == "channel" else ""
            label = f"{who}" + (f" ({name})" if name else "")
            eng._event(("Muted " if value else "Unmuted ") + label + ".", "person")
        return True, ""

    def _record_change(self, address: str, label: str, param: str, before, after) -> None:
        self.engine.session_log.record("change", origin="mixer", address=address, label=label,
                                       before=log_value(param, before), after=log_value(param, after),
                                       reason="Mixer page")

    def _set_bus_param(self, m, param: str, value) -> tuple[bool, str]:
        """A bus control. Only people change buses, so the assistant is not told."""
        if not isinstance(m, int) or isinstance(m, bool) or m not in xc.BUSES:
            return False, "That bus does not exist."
        bands = len(xc.BUS_EQ_BANDS)
        if param == "pan" or not xc.is_valid_param(param, bands=bands):
            return False, "That control does not exist."
        try:
            tail, osc_value = xc.encode(param, value, bands=bands,
                                        fader_ceiling_db=self.engine.guard.limits.fader_abs_max_db)
        except xc.ParamError as error:
            return False, str(error)
        base = xc.bus(m)
        address, label = base + tail, f"Bus {m} {control_name(param)}"
        before = self._raw(address)
        self._write_checked(address, osc_value, param, label)
        self._record_change(address, label, param, before, osc_value)
        if param == "mute":
            name = self._name(base)
            who = f"bus {m}" + (f" ({name})" if name else "")
            self.engine._event(("Muted " if value else "Unmuted ") + who + ".", "person")
        return True, ""

    def _set_solo(self, target: str, n, value) -> tuple[bool, str]:
        if target not in ("channel", "bus"):
            return False, "That control does not exist."
        if not isinstance(n, int):
            return False, f"That {target} does not exist."
        try:
            address = xc.solo_address(target, n)
        except xc.ParamError:
            return False, f"That {target} does not exist."
        short = f"Ch {n}" if target == "channel" else f"Bus {n}"
        before = self._raw(address)
        self._write_checked(address, 1 if value else 0, "solo", f"{short} solo")
        self._record_change(address, f"{short} solo", "solo", before, 1 if value else 0)
        name = self._name(xc.ch(n) if target == "channel" else xc.bus(n))
        who = f"{target} {n}" + (f" ({name})" if name else "")
        self.engine._event(("Soloed " if value else "Solo off for ") + who + ".", "person")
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
            self.engine.session_log.record(
                "change", origin="mixer", address=route.gain_address, label=f"Ch {n} preamp gain",
                before=round(current_db, 2), after=round(new_db, 2), reason="Mixer page")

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
