"""Safety guard: every change this app makes to the console passes through here.

The guard answers one question: "may this control move by this much right
now?" It enforces

* a small maximum step per move (smaller for automatic moves),
* a maximum total drift from where the app first found each control,
* hard absolute limits that no setting can exceed,
* a cool-down between automatic moves of the same control,
* "humans win": if someone moves any control on a mix by hand (on the board
  or the iPad), automatic moves on that whole mix pause for a while, and
  the new position of anything the app had changed becomes its starting
  point,
* a master "hands off" switch that blocks all writes.

It also remembers each control's original value so every change the app
made can be reverted in one step. Besides dB controls, this covers
"settings" (band type, frequency, Q, EQ on/off, low cut), which are kept as
raw console values: types and switches are compared exactly, frequency, Q and
low cut within half a console step.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, asdict
from typing import Optional

from mixer.x32_channels import setting_tolerance


class Origin(str, enum.Enum):
    AUTO = "auto"  # the app decided by itself
    APPROVED = "approved"  # a person tapped Apply on a suggestion
    MANUAL = "manual"  # a person used a nudge button


@dataclass
class Limits:
    auto_step_db: float = 1.0
    approved_step_db: float = 3.0
    min_interval_s: float = 8.0
    eq_max_cut_db: float = 4.0
    eq_max_boost_db: float = 2.0
    fader_max_down_db: float = 6.0
    fader_max_up_db: float = 2.0
    eq_abs_min_db: float = -12.0
    eq_abs_max_db: float = 4.0
    fader_abs_max_db: float = 5.0
    auto_boost: bool = False
    external_hold_s: float = 60.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Plan:
    allowed: bool
    new_db: float
    applied_db: float
    reason: str = ""


ECHO_TOLERANCE_DB = 0.3  # the console rounds values; ignore its echo of our own writes


def scope_of(address: str) -> str:
    """The mix an address belongs to: '/main/st/eq/2/g' -> 'main/st', '/mtx/01/...' -> 'mtx/01'."""
    return "/".join(address.strip("/").split("/")[:2])
EQ_STEP_DB = 0.25  # the X32 EQ gain resolution


def _same_setting(address: str, a: float, b: float) -> bool:
    """Settings are raw values: frequency, Q and low cut match within half a console step."""
    return abs(a - b) <= setting_tolerance(address) + 1e-9


class SafetyGuard:
    def __init__(self, limits: Optional[Limits] = None) -> None:
        self.limits = limits or Limits()
        self.hands_off = False
        self._baseline_db: dict[str, float] = {}
        self._original_raw: dict[str, float] = {}
        self._last_change: dict[str, float] = {}
        self._last_set_db: dict[str, float] = {}
        self._seen_db: dict[str, float] = {}
        # Settings are kept apart from the dB maps so touched() and baseline() stay dB-only.
        self._last_set_raw: dict[str, float] = {}
        self._seen_raw: dict[str, float] = {}
        self._hold_until: dict[str, float] = {}  # keyed by mix, see scope_of()

    # ------------------------------------------------------------------ planning

    def plan(
        self,
        address: str,
        kind: str,  # "eq" or "fader"
        current_db: float,
        delta_db: float,
        origin: Origin,
        now: float,
    ) -> Plan:
        lim = self.limits

        def refuse(reason: str) -> Plan:
            return Plan(False, current_db, 0.0, reason)

        if self.hands_off:
            return refuse("Hands off is on, so nothing will be changed.")
        if abs(delta_db) < 0.05:
            return refuse("No change needed.")
        if origin == Origin.AUTO:
            if delta_db > 0 and not lim.auto_boost:
                return refuse("Automatic boosting is switched off.")
            if now < self._hold_until.get(scope_of(address), 0.0):
                return refuse("Someone adjusted this mix by hand, so the app is waiting.")
            if now - self._last_change.get(address, -1e9) < lim.min_interval_s:
                return refuse("Waiting between changes.")

        step = lim.auto_step_db if origin == Origin.AUTO else lim.approved_step_db
        delta = max(-step, min(step, delta_db))

        base = self._baseline_db.get(address, current_db)
        if kind == "eq":
            cut, boost = lim.eq_max_cut_db, lim.eq_max_boost_db
            abs_lo, abs_hi = lim.eq_abs_min_db, lim.eq_abs_max_db
        elif kind == "fader":
            cut, boost = lim.fader_max_down_db, lim.fader_max_up_db
            abs_lo, abs_hi = -90.0, lim.fader_abs_max_db
        else:
            return refuse(f"Unknown control type {kind!r}.")

        # Never force a control back inside a range it is already outside of;
        # only stop it from moving further out.
        lo = max(min(base - cut, current_db), min(abs_lo, current_db))
        hi = min(max(base + boost, current_db), max(abs_hi, current_db))
        new_db = min(max(current_db + delta, lo), hi)
        if kind == "eq":
            new_db = round(new_db / EQ_STEP_DB) * EQ_STEP_DB
            new_db = min(max(new_db, min(lo, current_db)), max(hi, current_db))

        applied = new_db - current_db
        if abs(applied) < 0.05:
            limit = cut if delta < 0 else boost
            return refuse(
                f"Limit reached: the app will not move this more than "
                f"{limit:g} dB from where it started."
            )
        return Plan(True, new_db, applied)

    # ------------------------------------------------------------------ bookkeeping

    def commit(
        self, address: str, before_db: float, before_raw: float, new_db: float, now: float
    ) -> None:
        """Record that a change was actually written."""
        if address not in self._baseline_db:
            self._baseline_db[address] = before_db
            self._original_raw[address] = before_raw
        self._last_change[address] = now
        self._last_set_db[address] = new_db
        # The console does not echo our writes, so this is now the last known value:
        # a person putting the old one back must count as a change.
        self._seen_db[address] = new_db

    def note_external(self, address: str, db: float, raw: float, now: float) -> bool:
        """A value arrived from the console. Returns True if a person moved it.

        The first value seen for a control is only a reading, not a change.
        The console's echo of our own writes is not a person either.
        """
        previous = self._seen_db.get(address)
        self._seen_db[address] = db
        ours = self._last_set_db.get(address)
        if ours is not None and abs(db - ours) <= ECHO_TOLERANCE_DB:
            return False
        if previous is None or abs(db - previous) <= ECHO_TOLERANCE_DB:
            return False
        self._hold_until[scope_of(address)] = now + self.limits.external_hold_s
        if address in self._baseline_db:  # the person's position is the new starting point
            self._baseline_db[address] = db
            self._original_raw[address] = raw
            self._last_set_db[address] = db
        return True

    def manual_override(self, address: str, db: float, raw: float, now: float) -> None:
        """A person moved a control through this app: automatic changes to that mix pause too."""
        self._seen_db[address] = db
        self._hold_until[scope_of(address)] = now + self.limits.external_hold_s
        if address in self._baseline_db:
            self._baseline_db[address] = db
            self._original_raw[address] = raw
            self._last_set_db[address] = db

    def commit_setting(self, address: str, before_raw: float, new_raw: float, now: float) -> None:
        """Record that a setting (anything but a dB control) was actually written."""
        self._original_raw.setdefault(address, before_raw)
        self._last_change[address] = now
        self._last_set_raw[address] = new_raw
        self._seen_raw[address] = new_raw  # as in commit()

    def note_external_setting(self, address: str, raw: float, now: float) -> bool:
        """note_external() for a setting. Returns True if a person changed it."""
        ours = self._last_set_raw.get(address)
        previous = self._seen_raw.get(address)
        self._seen_raw[address] = raw
        if ours is not None and _same_setting(address, raw, ours):
            return False
        if previous is None or _same_setting(address, raw, previous):
            return False
        self.manual_setting(address, raw, now)
        return True

    def manual_setting(self, address: str, raw: float, now: float) -> None:
        """A person changed a setting: hold its mix and keep their value."""
        self._seen_raw[address] = raw
        self.hold(scope_of(address), now)
        if address in self._last_set_raw:  # the person's value is the new starting point
            self._original_raw[address] = raw
            self._last_set_raw[address] = raw

    def record(self, address: str) -> tuple:
        """What the guard would put back, and measures its limits from, for one control."""
        return tuple(store.get(address) for store in self._records())

    def _records(self) -> tuple[dict, ...]:
        return (self._baseline_db, self._original_raw, self._last_set_db, self._last_set_raw)

    def note_refused(self, address: str, raw: float, db: Optional[float] = None,
                     before: Optional[tuple] = None, ours: Optional[tuple] = None) -> None:
        """The console did not take a person's write: its value, not ours, is what is there.

        ``db`` is given for the dB controls. Without the new seen value, the read-back's
        own reply would look like someone changing it back by hand.

        ``before`` and ``ours`` are :meth:`record` from either side of noting the write,
        for when nothing of it reached the console: the old record is put back, unless
        something has changed it since. Without ``before`` the console's value is a
        person's (an earlier value of a sweep) and is the new starting point.
        """
        if db is None:
            self._seen_raw[address] = raw
        else:
            self._seen_db[address] = db
        if before is None:
            if db is None and address in self._last_set_raw:
                self._original_raw[address] = raw
                self._last_set_raw[address] = raw
            elif db is not None and address in self._baseline_db:
                self._baseline_db[address] = db
                self._original_raw[address] = raw
                self._last_set_db[address] = db
            return
        if self.record(address) != ours:
            return
        for store, value in zip(self._records(), before):
            if value is None:
                store.pop(address, None)
            else:
                store[address] = value

    def held_until(self, scope: str) -> Optional[float]:
        return self._hold_until.get(scope)

    def release_hold(self, scope: str, ours: float, before: Optional[float]) -> None:
        """Undo a hold that a refused write started, unless something has extended it since."""
        if self._hold_until.get(scope) != ours:
            return
        if before is None:
            self._hold_until.pop(scope, None)  # another thread may have cleared it
        else:
            self._hold_until[scope] = before

    def hold(self, scope: str, now: float) -> None:
        """Pause automatic changes to a mix, e.g. 'ch/08'."""
        self._hold_until[scope] = now + self.limits.external_hold_s

    def baseline(self, address: str) -> Optional[float]:
        return self._baseline_db.get(address)

    def touched(self) -> list[str]:
        return list(self._baseline_db)

    def has_reverts(self) -> bool:
        """Whether there is anything, gain or setting, to put back."""
        return bool(self._original_raw)

    def take_reverts(self) -> list[tuple[str, float]]:
        """Original raw values of everything the app changed; clears the record."""
        items = list(self._original_raw.items())
        # The caller writes these back, unechoed, so they become the last known values.
        self._seen_db.update(self._baseline_db)
        for address in self._last_set_raw:
            self._seen_raw[address] = self._original_raw[address]
        self._baseline_db.clear()
        self._original_raw.clear()
        self._last_change.clear()
        self._last_set_db.clear()
        self._last_set_raw.clear()
        self._hold_until.clear()
        return items
