"""Channel EQ help: starting EQs and small changes from listening, per channel.

This joins the confirmed channel list, the analyser listener and the channel
judge, and turns what they find into :class:`Suggestion`\\ s for the engine.
The engine resolves, applies and logs those like the Main mix's own, through
the same safety guard. Nothing here acts on a channel that is Leave alone,
playback or not confirmed.

Threads: the engine's lock guards everything here except the listener, which
has its own. Console reads (``refresh``, the listener's ``tick``) happen
without the engine lock, because the client's receive thread needs it to
deliver the replies.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from ai.advisor import Suggestion, hz_text
from ai.channel_eq import (ChannelEq, Write, band_hz_text, describe_changes, is_flat, lowcut_text,
                           preset_writes, read_channel_eq)
from ai.channel_judge import ChannelJudge
from ai.instruments import LEAVE_ALONE, Instrument, load_instruments
from app.channel_bank import RTA_POSITION, RTA_SOURCE
from app.channel_list import ChannelEntry, ChannelList
from app.rta_listener import RtaListener
from mixer import x32_channels as xc
from mixer.x32_values import MixTarget, eq_freq_to_hz, eq_gain_to_db

if TYPE_CHECKING:
    from app.engine import Engine

log = logging.getLogger(__name__)

EQ_REFRESH_SECONDS = 20.0
FRESH_SECONDS = 600.0  # how long a Start fresh offer stays up
# A reading that ends this soon after a change may have started before it.
VISIT_MARGIN_S = 0.5

_CHANNEL = re.compile(r"^/ch/(\d\d)(/.+)$")
_EQ_TAILS = frozenset(address[len(xc.ch(1)):] for address in xc.eq_addresses(1))
_LIST_TAILS = ("/config/name", "/config/source")


class ChannelHelp:
    def __init__(self, engine: "Engine", path: Path, listener_overrides: Optional[dict] = None) -> None:
        self.engine = engine
        self._lock = engine._lock
        self.instruments: dict[str, Instrument] = load_instruments()
        self.channels = ChannelList(path, self.instruments)
        self.judge = ChannelJudge()
        self.listener = RtaListener(lambda: engine.client, lambda: engine.meters,
                                    **(listener_overrides or {}))
        self._fresh: dict[int, float] = {}  # leader -> Start fresh offer ends
        self._forgot_at: dict[int, float] = {}
        self._hand_logged: dict[int, float] = {}
        self._found: set[str] = set()  # findings already in the session log
        self._list_dirty = True
        self._hands_off_sent = False
        self._hands_off_lock = threading.Lock()
        self._fetch_lock = threading.Lock()
        self._eq_read_at: dict[int, float] = {}
        self._fetching: set[int] = set()

    # ------------------------------------------------------------------ console values

    def _value(self, address: str):
        """The console's value as it sent it (ints stay ints), or None."""
        client = self.engine.client
        values = client.cached(address) if client else None
        if not values:
            return None
        value = values[0]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return value

    def _read(self, n: int) -> Optional[list[ChannelEq]]:
        """Every member's EQ, or None if any is not known yet."""
        eqs = [read_channel_eq(m, self._value) for m in self.channels.members(n)]
        return None if any(eq is None for eq in eqs) else eqs

    def _muted(self, n: int) -> bool:
        return self._value(f"{xc.ch(n)}/mix/on") != 1

    # ------------------------------------------------------------------ names

    def _leader(self, n: int) -> int:
        entry = self.channels.entry_for(n)
        return entry.n if entry is not None else n

    def _helped(self, n: int) -> bool:
        return self.channels.helped_kind(n) != LEAVE_ALONE

    def label(self, n: int) -> str:
        """``Ch 5 Acoustic guitar``: the number, then the instrument."""
        entry = self.channels.entry_for(n)
        kind = entry.kind if entry is not None else LEAVE_ALONE
        return f"Ch {self._leader(n)} {self.instruments[kind].label}"

    def channel_target(self, n: int) -> MixTarget:
        n = self._leader(n)
        return MixTarget(f"ch{n:02d}", self.label(n), xc.ch(n))

    def partner_of(self, n: int) -> Optional[int]:
        others = [m for m in self.channels.members(n) if m != n]
        return others[0] if others else None

    # ------------------------------------------------------------------ the channel list

    def _update_list(self) -> None:
        """Take in the console's names, links and routing (engine lock held)."""
        names, links, routing, playback = {}, set(), {}, set()
        for n in xc.CHANNELS:
            client = self.engine.client
            name = client.cached(f"{xc.ch(n)}/config/name") if client else None
            if not name:
                return  # not read yet: a partial list could confirm the wrong things
            names[n] = str(name[0] or "")
        for address in xc.CHLINK_ADDRESSES:
            value = self._value(address)
            if value is None:
                return
            if value:
                links.add(int(address.rsplit("/", 1)[1].split("-")[0]))
        for block, address in enumerate(xc.ROUTING_ADDRESSES):
            value = self._value(address)
            if value is None:
                return
            routing[block] = int(value)
        for n in xc.CHANNELS:
            source = self._value(f"{xc.ch(n)}/config/source")
            if source is None:
                return
            if xc.is_playback(int(source), routing):
                playback.add(n)
        before = self._helped_kinds()
        if self.channels.update(names, links, playback):
            self._list_changed(before)

    def _helped_kinds(self) -> dict[int, str]:
        return {n: self.channels.helped_kind(n) for n in xc.CHANNELS}

    def _list_changed(self, before: dict[int, str]) -> None:
        now = self.engine._clock()
        for n, kind in self._helped_kinds().items():
            if kind != before.get(n):
                self.judge.forget(n)
                self._forgot_at[n] = now
                self._fresh.pop(n, None)
        eng = self.engine

        def keep(target: str) -> bool:
            return not target.startswith("ch:") or self._helped(int(target[3:]))

        eng._findings = [f for f in eng._findings if keep(f.target)]
        eng._proposals = [p for p in eng._proposals if keep(p.get("target", "main"))]

    def confirm(self, kinds: dict[int, str], names: dict[int, str]) -> tuple[bool, str]:
        """Confirm the list a person checked. ``names``: the channel names they were shown."""
        with self._lock:
            if not self._shown_is_current(names) or any(n not in names for n in kinds):
                return False, "The channel list changed while you were choosing. Please check it again."
            before = self._helped_kinds()
            ok, message = self.channels.confirm(kinds)
            if not ok:
                return ok, message
            self._list_changed(before)
            helped = self._helped_members()
            self.engine._event("Channel list confirmed.", "info")
        self._fetch_soon(helped)
        return True, ""

    def _shown_is_current(self, names: dict[int, str]) -> bool:
        """Every row shown still has its name, and no named channel was left out."""
        for n, name in names.items():
            entry = self.channels.entry_for(n)
            if entry is None or entry.n != n or entry.name != name:
                return False
        return all(e.n in names for e in self.channels.entries() if e.name and not e.playback)

    def _helped_members(self) -> list[int]:
        return [m for e in self.channels.entries() if self._helped(e.n)
                for m in self.channels.members(e.n)]

    # ------------------------------------------------------------------ reading EQs

    def refresh(self) -> None:
        """From the engine's poll thread: update the list, re-read EQs now and then."""
        with self._lock:
            self._update_list()
            members = self._helped_members()
        now = time.monotonic()
        with self._fetch_lock:
            due = [n for n in members if now - self._eq_read_at.get(n, -1e9) >= EQ_REFRESH_SECONDS]
        self._fetch_eq(due)

    def _fetch_soon(self, channels: list[int]) -> None:
        if channels:
            self.engine.spawn(self._fetch_eq, channels)

    def _fetch_eq(self, channels: list[int]) -> None:
        with self._fetch_lock:
            channels = [n for n in channels if n not in self._fetching]
            self._fetching.update(channels)
        try:
            for n in channels:
                self.engine.channels._fetch(xc.eq_addresses(n))
                with self._fetch_lock:
                    self._eq_read_at[n] = time.monotonic()
        finally:
            with self._fetch_lock:
                self._fetching.difference_update(channels)

    # ------------------------------------------------------------------ listening

    def tick(self, now: float) -> None:
        """Every engine tick, without the engine lock held: carry the visits on."""
        with self._lock:
            if self._list_dirty:
                self._list_dirty = False
                self._update_list()
            visits = self._visit_list()
        self.sync_hands_off()
        result = self.listener.tick(now, visits)
        if result is None:
            return
        n, reading = result
        with self._lock:
            if not self._helped(n):
                return
            margin = self.listener.settle_s + self.listener.dwell_s + VISIT_MARGIN_S
            if now - self._forgot_at.get(n, -1e9) < margin:
                return  # partly heard before the last change
            self.judge.add(n, reading)
            self.engine.session_log.record(
                "channel_visit", n=n, kind=self.channels.helped_kind(n),
                bands=[round(float(v), 1) for v in reading], quiet=self.judge.quiet(n))

    def _visit_list(self) -> list[int]:
        if self.engine.mode == "monitor":  # Watch writes nothing, not even the analyser source
            return []
        return [e.n for e in self.channels.entries() if self._helped(e.n) and not self._muted(e.n)]

    def sync_hands_off(self) -> None:
        """Tell the listener when Hands off changes (it puts the analyser back at once).

        The guard is read under this lock, so a tick that looked earlier can never
        undo what the Hands off button just sent.
        """
        with self._hands_off_lock:
            on = self.engine.guard.hands_off
            if on != self._hands_off_sent:
                self._hands_off_sent = on
                self.listener.hands_off(on)

    def forget(self, n: int, now: Optional[float] = None) -> None:
        """Drop what was heard on a channel, after any change to it."""
        n = self._leader(n)
        self.judge.forget(n)
        self._forgot_at[n] = self.engine._clock() if now is None else now

    def forget_all(self) -> None:
        now = self.engine._clock()
        for n in xc.CHANNELS:
            self.judge.forget(n)
            self._forgot_at[n] = now

    # ------------------------------------------------------------------ suggestions

    def findings(self, now: float) -> list[Suggestion]:
        out: list[Suggestion] = []
        heard: dict[str, dict] = {}
        for entry in self.channels.entries():
            n = entry.n
            kind = self.channels.helped_kind(n)
            if kind == LEAVE_ALONE:
                continue
            inst = self.instruments[kind]
            label = f"Ch {n} {inst.label}"
            offer = self._preset_offer(n, inst, label, now)
            if offer is not None:
                out.append(offer)
            if self._muted(n) or self.judge.quiet(n):
                continue
            found = self.judge.finding(n, inst)
            if found is None:
                continue
            delta = round(found.delta_db * 2) / 2
            hz, where = found.centre_hz, hz_text(found.centre_hz)
            if delta < 0:
                detail = (f"The console's analyser hears {label} about {abs(found.dev_db):.0f} dB "
                          f"louder than expected around {where}. Suggest cutting {where} on this channel.")
            else:
                detail = (f"The console's analyser hears {label} about {abs(found.dev_db):.0f} dB "
                          f"quieter than expected around {where}. Suggest a small boost at {where} "
                          f"on this channel.")
            sid = f"ch{n}:{'cut' if delta < 0 else 'boost'}{hz}"
            heard[sid] = {"n": n, "kind": kind, "centre_hz": hz, "delta_db": delta, "word": found.word}
            out.append(Suggestion(
                id=sid, kind="eq", severity="notice",
                title=f"{label}: too {found.word.lower()} around {where}", detail=detail,
                target=f"ch:{n}", param="eq", centre_hz=hz, delta_db=delta,
            ))
        for sid in heard.keys() - self._found:
            self.engine.session_log.record("channel_finding", **heard[sid])
        self._found = set(heard)
        return out

    def _preset_offer(self, n: int, inst: Instrument, label: str, now: float) -> Optional[Suggestion]:
        if self._fresh.get(n, 0.0) <= now:
            self._fresh.pop(n, None)
            fresh = False
        else:
            fresh = True
        eqs = self._read(n)
        if eqs is None or not (fresh or all(is_flat(eq) for eq in eqs)):
            return None
        preview = self.preview(n)
        if preview is None or not preview[0]:
            return None
        summary = _summary(inst)
        if fresh:
            detail = (f"You asked to start fresh on {label}. This replaces its EQ with a gentle "
                      f"starting EQ for {inst.label.lower()}: {summary}.")
        else:
            detail = (f"{label} has no EQ yet. A gentle starting EQ for {inst.label.lower()} is "
                      f"ready: {summary}. Nothing changes until you apply it.")
        return Suggestion(
            id=f"preset:{n}", kind="eq", severity="info",
            title=f"{label}: starting EQ available", detail=detail,
            target=f"ch:{n}", param="preset",
        )

    def offer_fresh(self, n: int) -> tuple[bool, str]:
        if not isinstance(n, int) or isinstance(n, bool) or n not in xc.CHANNELS:
            return False, "That channel does not exist."
        with self._lock:
            entry = self.channels.entry_for(n)
            if entry is None:
                return False, f"There is no channel {n}."
            if not self._helped(n):
                return False, f"Ch {n} is set to Leave alone, so the app won't change its EQ."
            self._fresh[entry.n] = self.engine._clock() + FRESH_SECONDS
            self.engine._dismissed.pop(f"preset:{entry.n}", None)
            members = self.channels.members(entry.n)
        self._fetch_soon(members)
        return True, ""

    # ------------------------------------------------------------------ starting presets

    def preview(self, n: int) -> Optional[tuple[list[Write], list[dict]]]:
        """The preset writes for the channel and its partner, and the leader's before/after."""
        with self._lock:
            n = self._leader(n)
            kind = self.channels.helped_kind(n)
            if kind == LEAVE_ALONE:
                return None
            inst = self.instruments[kind]
            writes: list[Write] = []
            for m in self.channels.members(n):
                eq = read_channel_eq(m, self._value)
                if eq is None:
                    return None
                writes += preset_writes(m, eq, self._value, inst)
            mine = [w for w in writes if w.address.startswith(xc.ch(n) + "/")]
            return writes, describe_changes(mine)

    def apply_preset(self, n: int, now: float) -> tuple[bool, str]:
        """A person approved a starting EQ. Never called by Auto."""
        eng = self.engine
        with self._lock:
            if eng.mode == "monitor":
                return False, "Switch to Suggest or Auto to make changes."
            if eng.guard.hands_off:
                return False, "Hands off is on, so nothing will be changed."
            client = eng.client
            if client is None or not client.online:
                return False, "Can't reach the console right now."
            n = self._leader(n)
            if not self._helped(n):
                return False, f"Ch {n} is set to Leave alone, so the app won't change its EQ."
            preview = self.preview(n)
            if preview is None:
                return False, f"Can't read the EQ on Ch {n} right now."
            writes = preview[0]
            if not writes:
                return False, "That channel already has this starting EQ."
            lim = eng.guard.limits
            for w in writes:
                if w.kind == "gain" and not lim.eq_abs_min_db <= eq_gain_to_db(w.raw) <= lim.eq_abs_max_db:
                    return False, "This starting EQ goes past the safe limits, so it can't be applied."
            for w in writes:
                client.set(w.address, w.raw)
                eng._record_change("approved", w.address, f"{self.label(n)} EQ", w.before_raw, w.raw,
                                   "Starting EQ")
                if w.kind == "gain":
                    eng.guard.commit(w.address, eq_gain_to_db(w.before_raw), float(w.before_raw),
                                     eq_gain_to_db(w.raw), now)
                else:
                    eng.guard.commit_setting(w.address, w.before_raw, w.raw, now)
            self.forget(n, now)
            self._fresh.pop(n, None)
            inst = self.instruments[self.channels.helped_kind(n)]
            eng._event(f"You approved a starting EQ for {self.label(n)}: {_summary(inst)}.", "approved")
            return True, ""

    # ------------------------------------------------------------------ the console

    def may_write(self, address: str) -> bool:
        """False for any channel address whose channel the app must leave alone."""
        if not address.startswith("/ch/"):
            return True
        match = _CHANNEL.match(address)
        if match is None:
            return False
        n = int(match.group(1))
        with self._lock:
            return n in xc.CHANNELS and self._helped(n)

    def on_console_change(self, address: str, raw, now: float) -> None:
        """The console reported a value (a push or a reply to a read)."""
        if address in (RTA_SOURCE, RTA_POSITION):
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                self.listener.console_reported(address, int(raw), now)
            return
        if address.startswith(("/config/chlink/", "/config/routing/IN/")):
            self._list_dirty = True
            return
        match = _CHANNEL.match(address)
        if match is None:
            return
        n, tail = int(match.group(1)), match.group(2)
        if tail in _LIST_TAILS:
            self._list_dirty = True
            return
        if tail not in _EQ_TAILS or isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return
        guard = self.engine.guard
        with self._lock:
            if tail.endswith("/g"):
                person = guard.note_external(address, eq_gain_to_db(raw), float(raw), now)
            else:
                person = guard.note_external_setting(address, raw, now)
            if person:
                value = round(eq_gain_to_db(raw), 2) if tail.endswith("/g") else raw
                self.engine.session_log.record("hand_change", address=address,
                                               label=f"{self.label(n)} EQ", value=value)
                self.hand_change(n, now, announce=True)

    def hand_change(self, n: int, now: float, announce: bool = False) -> None:
        """A person changed a channel's EQ: hold both channels of a pair, forget readings."""
        with self._lock:
            guard = self.engine.guard
            for m in self.channels.members(n):
                guard.hold(xc.ch(m).strip("/"), now)
            leader = self._leader(n)
            self.forget(leader, now)
            hold = guard.limits.external_hold_s
            if announce and self._helped(leader) and now - self._hand_logged.get(leader, -1e9) >= hold:
                self._hand_logged[leader] = now
                self.engine._event(
                    f"Someone changed the EQ on {self.label(leader)} by hand. Automatic changes "
                    f"to it are paused for {hold:.0f} seconds.", "person")

    # ------------------------------------------------------------------ reporting

    def snapshot(self, now: float) -> dict:
        with self._lock:
            listening = self.listener.state(now)
            current = {f.target for f in self.engine._findings}
            rows = []
            for e in self.channels.entries():
                eqs = self._read(e.n)
                rows.append({
                    "n": e.n, "partner": e.partner, "name": e.name,
                    "kind": e.kind, "kind_label": self.instruments[e.kind].label,
                    "guessed": e.guessed, "confirmed": e.confirmed, "playback": e.playback,
                    "flat": None if eqs is None else all(is_flat(eq) for eq in eqs),
                    "status": self._status(e, listening, current),
                    "changes": self._changes(e.n),
                })
            return {
                "needs_setup": self.channels.needs_setup,
                "listening": listening,
                "kinds": [[i.id, i.label] for i in self.instruments.values()],
                "channels": rows,
            }

    def _status(self, e: ChannelEntry, listening: dict, current: set[str]) -> str:
        if e.playback:
            return "playback"
        if not self._helped(e.n):
            return "leave_alone"
        if listening["listening"] and listening["channel"] == e.n:
            return "listening"
        if f"ch:{e.n}" in current:
            return "suggestion"
        if self._muted(e.n) or self.judge.quiet(e.n):
            return "quiet"
        if self.judge.visits(e.n) >= self.judge.visits_needed:
            return "right"
        return "waiting"  # not heard yet

    def _changes(self, n: int) -> list[dict]:
        """The app's gain changes on this channel, from its starting point."""
        guard, base = self.engine.guard, f"{xc.ch(n)}/eq/"
        out = []
        for address in guard.touched():
            if not (address.startswith(base) and address.endswith("/g")):
                continue
            start, raw = guard.baseline(address), self._value(address)
            if start is None or raw is None:
                continue
            delta = eq_gain_to_db(raw) - start
            if abs(delta) < 0.05:
                continue
            band = address[len(base):].split("/")[0]
            freq = self._value(f"{base}{band}/f")
            what = f"Band {band}" if freq is None else band_hz_text(eq_freq_to_hz(freq))
            out.append({"what": what, "delta_db": round(delta, 2)})
        return out


def _summary(inst: Instrument) -> str:
    """``low cut 100 Hz, −2 dB at 250 Hz, +1.5 dB at 5 kHz``"""
    parts = [] if inst.lowcut_hz is None else [f"low cut {lowcut_text(inst.lowcut_hz)}"]
    for band in inst.bands:
        if abs(band.gain_db) < 0.05:
            continue
        sign = "+" if band.gain_db > 0 else "\u2212"
        parts.append(f"{sign}{abs(band.gain_db):g} dB at {band_hz_text(band.hz)}")
    return ", ".join(parts)
