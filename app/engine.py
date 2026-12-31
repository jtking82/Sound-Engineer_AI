"""The engine: connects the microphone, advisor, safety guard and console.

It owns the three operating modes:

* ``monitor``: listen and report only. Nothing is proposed or changed.
* ``suggest``: propose changes; a person taps Apply.
* ``auto``: apply small, bounded changes by itself.

``snapshot()`` returns everything the dashboard needs as plain data.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from ai.advisor import TOO_LITTLE, TOO_MUCH, Advisor, Suggestion, hz_text
from ai.safety import Limits, Origin, Plan, SafetyGuard
from app.channel_bank import RTA_POSITION, RTA_SOURCE, ChannelBank
from app.channel_help import ChannelHelp
from app.channel_list import channels_path
from app.pco_settings import PcoSettings
from app.service_demo import demo_order
from app.service_state import NOT_SET_UP_TEXT, ServiceState
from app.service_sync import ServiceSync
from app.session_log import SessionLog
from app.settings import MODES, Settings
from audio.bands import BandAnalyzer, LevelFrame
from mixer.x32_client import X32_PORT, X32Client
from mixer.x32_meters import MeterFeed
from mixer.x32_values import (
    MixTarget,
    db_to_eq_gain,
    db_to_fader,
    eq_freq_to_hz,
    eq_gain_to_db,
    fader_to_db,
    main_target,
    stream_target,
)

log = logging.getLogger(__name__)

TICK_SECONDS = 0.2
FRAME_STALE_SECONDS = 2.0
DISMISS_SECONDS = 300.0
# If auto mode makes this many changes within the window, it hands control back.
RUNAWAY_CHANGES = 12
RUNAWAY_WINDOW_S = 600.0
MODE_NAMES = {"monitor": "Watch", "suggest": "Suggest", "auto": "Auto"}
USABLE_EQ_TYPES = {1, 2, 3, 4}  # shelves and parametric bands have a gain control
MAX_EQ_REACH_OCTAVES = 0.5  # an EQ band this close to the problem can be used for it
SOUND_LOG_SECONDS = 5.0


def limits_from(settings: Settings) -> Limits:
    return Limits(
        auto_step_db=settings.auto_step_db,
        approved_step_db=settings.approved_step_db,
        min_interval_s=settings.min_interval_s,
        eq_max_cut_db=settings.eq_max_cut_db,
        eq_max_boost_db=settings.eq_max_boost_db,
        fader_max_down_db=settings.fader_max_down_db,
        fader_max_up_db=settings.fader_max_up_db,
        auto_boost=settings.auto_boost,
    )


class Engine:
    def __init__(
        self,
        settings: Settings,
        source,
        x32_port: int = X32_PORT,
        simulated: bool = False,
        clock: Callable[[], float] = time.monotonic,
        advisor_overrides: Optional[dict] = None,
        change_log: Optional[Path] = None,
        pco: Optional[PcoSettings] = None,
        channels_file: Optional[Path] = None,
        listener_overrides: Optional[dict] = None,
        session_log: Optional[SessionLog] = None,
    ) -> None:
        self.session_log = session_log or SessionLog.disabled()
        self._sound_at: Optional[float] = None
        self._logged_suggestions: dict[str, dict] = {}
        self._logged_item: Optional[dict] = None
        self.settings = settings
        self._pco = pco
        self._pco_client = None
        self.service = ServiceState()
        self._change_log = change_log
        self._advisor_overrides = advisor_overrides or {}
        self.source = source
        self.x32_port = x32_port
        self.simulated = simulated
        self._clock = clock
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._helpers: list[threading.Thread] = []  # short jobs, see spawn()
        self._helpers_lock = threading.Lock()
        self._connecting: Optional[threading.Thread] = None

        self.main: MixTarget = main_target()
        self.stream: MixTarget = stream_target(settings.stream_matrix)
        self.guard = SafetyGuard(limits_from(settings))
        self.advisor = self._make_advisor()
        sample_rate = getattr(source, "resolve_sample_rate", lambda: source.sample_rate)()
        self.analyzer = BandAnalyzer(sample_rate=sample_rate)
        self.client: Optional[X32Client] = None
        self.meters: Optional[MeterFeed] = None
        self.channels = ChannelBank(self)
        self.channel_help = ChannelHelp(self, channels_file or channels_path(), listener_overrides)

        self._frame: Optional[LevelFrame] = None
        self._proposals: list[dict] = []
        self._findings: list[Suggestion] = []
        self._dismissed: dict[str, float] = {}
        self._events: deque = deque(maxlen=100)
        self._auto_times: deque = deque()
        self._labels: dict[str, str] = {}
        self._polled_once = False
        self._report_log_failure()

        self.mode = settings.mode
        if self.mode == "auto":  # automatic mode is never switched on silently at start-up
            self.mode = "suggest"
            self._event("Started in Suggest mode. Automatic mode must be switched on each time.")

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._stop.clear()
        self._connect_console()
        self._start_service_order()
        self.source.start(self._on_audio)
        for target in (self._tick_loop, self._poll_loop):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2.0)
        self._threads.clear()
        self.channel_help.listener.release()  # put the console's analyser back
        self.source.stop()
        self._close_console()
        with self._helpers_lock:
            helpers, self._helpers = self._helpers, []
        for thread in helpers:  # they give up quickly once the console is closed
            thread.join(timeout=1.0)
        if self._pco_client is not None:
            self._pco_client.close()
            self._pco_client = None

    def _start_service_order(self) -> None:
        """Show the order of service: a made-up plan in practice mode, otherwise Planning Center.

        Planning Center is only ever read. If it is missing, wrong or unreachable the rest of
        the app carries on and the panel says so in plain words."""
        if self.simulated:
            self.service.set_order(demo_order())
            return
        if self._pco is None:
            self.service.set_problem(NOT_SET_UP_TEXT)
            return
        client = None
        if self._pco.configured:
            from planning_center.client import PlanningCenterClient

            client = self._pco_client = PlanningCenterClient(self._pco.app_id, self._pco.secret)
        sync = ServiceSync(client, self.service, self._pco.cache_path, self._pco.service_type)
        thread = threading.Thread(target=sync.run_forever, args=(self._stop,), daemon=True)
        thread.start()
        self._threads.append(thread)

    def spawn(self, target: Callable, *args) -> None:
        """Run a short job (such as reading values) on its own thread; stop() waits for it."""
        def run() -> None:
            try:
                target(*args)
            except Exception:
                log.exception("background job failed")

        thread = threading.Thread(target=run, daemon=True)
        with self._helpers_lock:
            self._helpers = [t for t in self._helpers if t.is_alive()]
            self._helpers.append(thread)
        thread.start()

    def _close_console(self) -> None:
        with self._lock:
            client, feed, connecting = self.client, self.meters, self._connecting
            self.client = self.meters = self._connecting = None
        if client is not None:
            client.close()  # a connect still under way gives up at once
        if connecting is not None and connecting is not threading.current_thread():
            connecting.join(timeout=2.0)
        if feed is not None:  # after the connect, which may have started it
            feed.stop()

    def _make_advisor(self) -> Advisor:
        s = self.settings
        calibrated = s.spl_offset_db is not None
        return Advisor(
            **{
                "tolerance_db": s.tolerance_db,
                "persist_s": s.persist_seconds,
                "slow_s": s.averaging_seconds / 2,
                "target_db": s.target_db,
                "level_limit_db": s.level_limit_db if calibrated else None,
                "spl_offset_db": s.spl_offset_db or 0.0,
                **self._advisor_overrides,
            }
        )

    def _connect_console(self) -> None:
        self._close_console()
        if not self.settings.x32_host:
            return
        client = X32Client(
            self.settings.x32_host, self.x32_port,
            on_change=self._on_console_change, on_meter=self._on_meter,
        )
        feed = MeterFeed(client.send)

        def connect() -> None:
            try:
                ok = client.connect(timeout=3.0)
            except OSError:
                log.exception("could not open the console connection")
                ok = False
            with self._lock:
                if self.client is not client:  # closed or replaced while we were connecting
                    return
                if ok:
                    self._event(f"Connected to the X32 at {self.settings.x32_host}.")
                else:
                    self._event(f"Could not reach an X32 at {self.settings.x32_host}. Still trying.")
                feed.start()

        thread = threading.Thread(target=connect, daemon=True)
        with self._lock:
            self.client, self.meters, self._connecting = client, feed, thread
        thread.start()

    def apply_settings(self, new: Settings) -> None:
        """Take on changed settings while running."""
        with self._lock:
            old = self.settings
            self.settings = new
            self.guard.limits = limits_from(new)
            self.advisor = self._make_advisor()
            self.stream = stream_target(new.stream_matrix)
            if new.mode != old.mode and new.mode in MODES:
                self.mode = new.mode
            reconnect = new.x32_host != old.x32_host
        if reconnect:
            self._connect_console()

    def _on_meter(self, address: str, blob: bytes) -> None:
        feed = self.meters
        if feed is not None:
            feed.on_meter(address, blob)

    # ------------------------------------------------------------------ audio in

    def _on_audio(self, block) -> None:
        frame = self.analyzer.push(block)
        if frame is not None:
            with self._lock:
                self._frame = frame

    # ------------------------------------------------------------------ console state

    def _watch_addresses(self) -> list[str]:
        addrs: list[str] = []
        for t in (self.main, self.stream):
            addrs += [t.fader, t.on, t.eq_on]
            for band in range(1, 7):
                addrs += [t.eq_gain(band), t.eq_freq(band), t.eq_type(band)]
        return addrs

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._refresh_console()
                if self._polled_once:
                    self.channels.refresh_overview()
                    self.channel_help.refresh()
            except Exception:
                log.exception("console refresh failed")
            self._stop.wait(5.0 if self._polled_once else 1.0)

    def _refresh_console(self) -> None:
        client = self.client
        if client is None:
            return
        for address in self._watch_addresses():
            if self._stop.is_set():
                return
            # A reply now would look newer than a write still waiting for its read-back.
            if self.channels.checking(address):
                continue
            if client.get(address, timeout=0.4) is None and not client.online:
                return  # console not answering; don't wait on every address
        self._polled_once = True

    def _raw(self, address: str) -> Optional[float]:
        client = self.client
        values = client.cached(address) if client else None
        if not values:
            return None
        try:
            return float(values[0])
        except (TypeError, ValueError):
            return None

    def _fader_db(self, t: MixTarget) -> Optional[float]:
        raw = self._raw(t.fader)
        return None if raw is None else fader_to_db(raw)

    def _eq_gain_db(self, t: MixTarget, band: int) -> Optional[float]:
        raw = self._raw(t.eq_gain(band))
        return None if raw is None else eq_gain_to_db(raw)

    def _eq_bands(self, t: MixTarget) -> dict[int, float]:
        """Bands that have a gain control, with their frequencies in Hz."""
        found = {}
        for band in range(1, 7):
            kind, freq = self._raw(t.eq_type(band)), self._raw(t.eq_freq(band))
            if kind is not None and freq is not None and int(kind) in USABLE_EQ_TYPES:
                found[band] = eq_freq_to_hz(freq)
        return found

    def _band_near(self, t: MixTarget, centre_hz: int) -> Optional[int]:
        import math

        best, best_distance = None, MAX_EQ_REACH_OCTAVES + 1e-9
        for band, hz in self._eq_bands(t).items():
            distance = abs(math.log2(hz / centre_hz))
            if distance < best_distance:
                best, best_distance = band, distance
        return best

    def _on_console_change(self, address: str, params: tuple) -> None:
        """Called when the console reports a value (including changes by other devices)."""
        self.channels.on_console_value(address)
        # The console reports every change on every channel. Only the two mixes
        # this app manages matter here; riding channel faders is normal mixing.
        mix = next((t for t in (self.main, self.stream) if address.startswith(t.base + "/")), None)
        if mix is None:
            if params and (address.startswith("/ch/") or address.startswith("/config/")
                           or address in (RTA_SOURCE, RTA_POSITION)):
                self.channel_help.on_console_change(address, params[0], self._clock())
            return
        if not params:
            return
        try:
            raw = float(params[0])
        except (TypeError, ValueError):
            return
        if address == mix.fader:
            db = fader_to_db(raw)
        elif "/eq/" in address and address.endswith("/g"):
            db = eq_gain_to_db(raw)
        else:
            return
        with self._lock:
            if self.guard.note_external(address, db, raw, self._clock()):
                self.session_log.record("hand_change", address=address,
                                        label=self._describe(mix, address), value=round(db, 2))
                self._event(
                    f"Someone changed {self._describe(mix, address)} by hand. Automatic "
                    f"changes to the {self._short(mix)} are paused for "
                    f"{self.guard.limits.external_hold_s:.0f} seconds.",
                    "person",
                )

    @staticmethod
    def _short(t: MixTarget) -> str:
        return "main mix" if t.key == "main" else "stream mix"

    def _describe(self, t: MixTarget, address: str) -> str:
        if address == t.fader:
            return f"the {self._short(t)} volume"
        band = int(address.split("/eq/")[1].split("/")[0])
        freq = self._raw(t.eq_freq(band))
        where = f"the {hz_text(round(eq_freq_to_hz(freq)))} EQ" if freq is not None else f"EQ band {band}"
        return f"{where} on the {self._short(t)}"

    # ------------------------------------------------------------------ main loop

    def _tick_loop(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            try:
                self.tick()
            except Exception:
                log.exception("tick failed")

    def tick(self) -> None:
        now = self._clock()
        self._report_log_failure()  # here, where no lock is held
        try:  # channel trouble must never stop the Main mix
            self.channel_help.tick(now)  # without the lock: it may wait for the console
        except Exception:
            log.exception("channel listening failed")
        with self._lock:
            frame = self._frame
            stale = frame is None or (time.time() - frame.timestamp) > FRAME_STALE_SECONDS
            if stale:
                findings = [Suggestion(
                    "nomic", "warning", "warning", "No audio from the microphone",
                    "The app is not receiving audio. Check the microphone, its USB cable "
                    "and the selected input in Settings.",
                )]
            else:
                findings = self.advisor.update(frame, now)
            try:
                findings = findings + self.channel_help.findings(now)  # even without the room mic
            except Exception:
                log.exception("channel suggestions failed")
            findings = [f for f in findings if self._dismissed.get(f.id, 0.0) <= now]
            self._findings = findings
            self._proposals = self._resolve_all(findings, now, stale)
            try:
                self._record_tick(now, stale)
            except Exception:  # recording must never stop the tick
                log.exception("could not record the session")

            if self.mode == "auto":
                main_ok = not stale and self._auto_allowed()
                channel_ok = self._channel_auto_allowed()
                for proposal in self._proposals:
                    plan = proposal.pop("_plan", None)
                    if plan is None or not plan.allowed or not proposal.get("_auto_ok"):
                        continue
                    if channel_ok if proposal.get("_channel") else main_ok:
                        try:
                            self._write(proposal, plan, Origin.AUTO, now)
                        except Exception:  # one channel's trouble must not stop the tick
                            if proposal.get("_channel") is None:
                                raise
                            log.exception("automatic change to %s failed", proposal.get("id"))
                        break  # one automatic change per tick, across Main and channels
            for proposal in self._proposals:
                proposal.pop("_plan", None)
                proposal.pop("_auto_ok", None)

    # ------------------------------------------------------------------ the session log

    def _report_log_failure(self) -> None:
        if self.session_log.take_failure():
            self._event("The session log can't be written, so this session isn't being recorded.",
                        "warning")

    def _record_tick(self, now: float, stale: bool) -> None:
        if self.session_log.path is None:
            return
        item = self.service.current()
        if item != self._logged_item:
            self._logged_item = item
            if item is not None:
                self.session_log.record("service", **item)
        if self._sound_at is None or now - self._sound_at >= SOUND_LOG_SECONDS:
            self._sound_at = now
            self._record_sound(stale)
        self._record_suggestions()

    def _record_sound(self, stale: bool) -> None:
        analysis = self.advisor.analysis
        client = self.client
        level = None if stale or analysis.level_db is None else round(analysis.level_db, 1)
        self.session_log.record(
            "sound", signal="none" if stale else analysis.signal, level_db=level,
            calibrated=self.settings.spl_offset_db is not None,
            settled=not stale and analysis.settled,
            bands=[] if stale else [
                {"hz": b.hz, "level_db": round(b.level_db, 1), "dev_db": round(b.dev_db, 1),
                 "state": b.state} for b in analysis.bands],
            mode=self.mode, hands_off=self.guard.hands_off,
            console_online=bool(client and client.online),
            main=self._sound_mix(self.main), stream=self._sound_mix(self.stream),
        )

    def _sound_mix(self, t: MixTarget) -> dict:
        fader, on = self._fader_db(t), self._raw(t.on)
        eq = []
        for band in range(1, 7):
            gain, freq = self._eq_gain_db(t, band), self._raw(t.eq_freq(band))
            if gain is not None:
                eq.append({"band": band, "hz": None if freq is None else round(eq_freq_to_hz(freq)),
                           "gain_db": round(gain, 2)})
        return {"fader_db": None if fader is None else round(fader, 1),
                "muted": None if on is None else not bool(on), "eq": eq}

    def _record_suggestions(self) -> None:
        """A line for each suggestion that appeared or went away.

        In Watch too, where the page shows none: that is what there is to learn from.
        """
        findings = {f.id: f for f in self._findings}
        shown = {}
        for p in self._proposals:
            finding = findings[p["id"]]
            shown[p["id"]] = {
                **{k: p[k] for k in ("id", "title", "kind", "target", "can_apply", "auto", "note")},
                "centre_hz": finding.centre_hz, "delta_db": finding.delta_db,
            }
        before, self._logged_suggestions = self._logged_suggestions, shown
        for sid, fields in before.items():
            if sid not in shown:
                self.session_log.record("suggestion", event="gone", mode=self.mode, **fields)
        for sid, fields in shown.items():
            if sid not in before:
                self.session_log.record("suggestion", event="shown", mode=self.mode, **fields)

    def _record_change(self, origin: str, address: str, label: str, before_raw, after_raw,
                       reason: str) -> None:
        def value(raw):
            if raw is None:
                return None
            if address.endswith("/fader"):
                return round(fader_to_db(raw), 2)
            if "/eq/" in address and address.endswith("/g"):
                return round(eq_gain_to_db(raw), 2)
            return raw

        self.session_log.record("change", origin=origin, address=address, label=label,
                                before=value(before_raw), after=value(after_raw), reason=reason)

    def _auto_allowed(self) -> bool:
        client = self.client
        if client is None or not client.online or self.guard.hands_off:
            return False
        if self._raw(self.main.on) == 0:  # Main is muted: nothing the room hears is coming from it
            return False
        return self.advisor.analysis.signal == "ok"

    def _channel_auto_allowed(self) -> bool:
        """Channels are judged from the console's analyser, so the room mic doesn't matter.

        While Main is muted nothing changes by itself, on channels either (suggestions still show).
        """
        client = self.client
        if client is None or not client.online or self.guard.hands_off:
            return False
        return self._raw(self.main.on) != 0

    # ------------------------------------------------------------------ proposals

    def _resolve_all(self, findings: list[Suggestion], now: float, stale: bool) -> list[dict]:
        origin = Origin.AUTO if self.mode == "auto" else Origin.APPROVED
        out = []
        for s in findings:
            proposal = {
                "id": s.id, "kind": s.kind, "severity": s.severity,
                "title": s.title, "detail": s.detail, "target": s.target,
                "can_apply": False, "button": "", "note": "", "auto": False,
            }
            if s.param is not None:
                try:
                    self._attach_change(proposal, s, origin, now)
                except Exception:  # one channel's trouble must not stop the Main mix
                    if not s.target.startswith("ch:"):
                        raise
                    log.exception("could not work out the change for %s", s.id)
                    continue
            out.append(proposal)
        return out

    def _attach_change(self, proposal: dict, s: Suggestion, origin: Origin, now: float) -> None:
        client = self.client
        channel = int(s.target[3:]) if s.target.startswith("ch:") else None
        if s.param == "preset":  # a starting EQ: always a person's decision, never Auto
            preview = self.channel_help.preview(channel)
            if self.guard.hands_off:
                problem = "Hands off is on, so nothing will be changed."
            elif client is None or not client.online:
                problem = "Can't read the console right now, so nothing can be changed."
            else:
                problem = "" if preview is not None else "Can't read this channel's EQ right now."
            proposal.update(
                can_apply=self.mode != "monitor" and not problem, auto=False,
                button="Apply starting EQ", changes=[] if preview is None else preview[1],
                note=problem,
            )
            return
        target = self.main if channel is None else self.channel_help.channel_target(channel)
        where = "on the main mix" if channel is None else f"on {target.label}"
        if s.param == "fader":
            target, kind = self.main, "fader"
            address, band = target.fader, None
            current = self._fader_db(target)
        else:
            kind = "eq"
            band = self._band_near(target, s.centre_hz or 0)
            if band is None:
                proposal["note"] = (
                    f"There is no EQ band near {hz_text(s.centre_hz)} {where}. "
                    f"Set one of its bands there on the X32 and I can adjust it."
                )
                return
            address = target.eq_gain(band)
            current = self._eq_gain_db(target, band)
            if self._raw(target.eq_on) == 0:
                proposal["note"] = f"The EQ is switched off {where}, so it can't be changed."
                return

        if client is None or not client.online or current is None:
            proposal["note"] = "Can't read the console right now, so nothing can be changed."
            return

        plan = self.guard.plan(address, kind, current, s.delta_db, origin, now)
        partner = None
        if channel is not None:
            problem, partner = self._partner_plan(channel, band, current, plan, origin, now)
            if problem:
                proposal["note"] = problem
                return
        label = (
            f"the main mix volume" if kind == "fader"
            else f"{hz_text(s.centre_hz)} {where}"
        )
        self._labels[address] = label
        proposal.update(
            address=address, _kind=kind, _current=current, _label=label, _centre=s.centre_hz,
            _channel=channel, _partner=partner,
            can_apply=plan.allowed and origin != Origin.AUTO,
            auto=origin == Origin.AUTO,
        )
        if plan.allowed:
            verb = "Turn down" if plan.applied_db < 0 and kind == "fader" else (
                "Turn up" if kind == "fader" else ("Cut" if plan.applied_db < 0 else "Boost"))
            proposal["button"] = f"{verb} {label} by {abs(plan.applied_db):g} dB"
            if origin == Origin.AUTO:
                proposal["note"] = "Adjusting automatically."
        else:
            proposal["note"] = plan.reason
        proposal["_plan"] = plan
        proposal["_auto_ok"] = origin == Origin.AUTO

    def _partner_plan(self, channel: int, band: int, current: float, plan: Plan,
                      origin: Origin, now: float) -> tuple[str, Optional[tuple]]:
        """For a linked pair: (refusal, None), or ("", the partner's write) if any.

        The partner's band must match the leader's, and its own plan must allow
        landing on the same value, so neither channel goes past its limits.
        """
        partner = self.channel_help.partner_of(channel)
        if partner is None:
            return "", None
        differ = (f"Ch {channel} and Ch {partner} have different EQ, so the app won't change "
                  f"them. Make them match on the board.")
        me, other = f"/ch/{channel:02d}", f"/ch/{partner:02d}"
        values = [self._raw(f"{base}{tail}") for tail in (f"/eq/{band}/type", f"/eq/{band}/f", "/eq/on")
                  for base in (me, other)]
        other_address = f"{other}/eq/{band}/g"
        other_raw = self._raw(other_address)
        if other_raw is None or any(v is None for v in values):
            return differ, None
        my_type, its_type, my_f, its_f, my_on, its_on = values
        if int(my_type) != int(its_type) or int(my_on) != int(its_on) \
                or abs(eq_freq_to_hz(my_f) / eq_freq_to_hz(its_f) - 1.0) > 0.01:
            return differ, None
        if not plan.allowed:
            return "", None
        other_db = eq_gain_to_db(other_raw)
        other_plan = self.guard.plan(other_address, "eq", other_db, plan.new_db - other_db, origin, now)
        if not other_plan.allowed or abs(other_plan.new_db - plan.new_db) > 0.01:
            if abs(other_db - current) > 0.05 or not other_plan.reason:
                return differ, None
            return other_plan.reason, None
        return "", (other_address, other_db, other_raw, other_plan)

    # ------------------------------------------------------------------ writing

    def _write(self, proposal: dict, plan: Plan, origin: Origin, now: float) -> None:
        address, kind = proposal["address"], proposal["_kind"]
        current = proposal["_current"]
        before_raw = self._raw(address)
        if before_raw is None or self.client is None:
            return
        if not self.channel_help.may_write(address):
            log.warning("Refused to write %s: that channel is left alone", address)
            return
        new_raw = db_to_fader(plan.new_db) if kind == "fader" else db_to_eq_gain(plan.new_db)
        self.client.set(address, float(new_raw))
        self.guard.commit(address, current, before_raw, plan.new_db, now)
        self._record_change(origin.value, address, proposal["_label"], before_raw, new_raw,
                            proposal.get("title", ""))
        partner = proposal.get("_partner")
        if partner is not None:  # a linked pair: both channels get the same value
            other, other_db, other_raw, other_plan = partner
            self.client.set(other, float(new_raw))
            self._record_change(origin.value, other, proposal["_label"], other_raw, new_raw,
                                proposal.get("title", ""))
            self.guard.commit(other, other_db, other_raw, other_plan.new_db, now)
        if proposal.get("_channel") is not None:
            self.channel_help.forget(proposal["_channel"], now)
        verb = "lowered" if plan.applied_db < 0 else "raised"
        what = f"{proposal['_label']} by {abs(plan.applied_db):g} dB (now {plan.new_db:+g} dB)"
        reason = proposal.get("title", "")
        if origin == Origin.AUTO:
            text = f"Automatically {verb} {what}. Reason: {reason}."
        elif origin == Origin.APPROVED:
            text = f"You approved it: {verb} {what}. Reason: {reason}."
        else:
            text = f"{verb.capitalize()} {what}."
        self._event(text, origin.value)
        if origin == Origin.AUTO:
            self._auto_times.append((now, proposal.get("_channel") is not None))
            while self._auto_times and now - self._auto_times[0][0] > RUNAWAY_WINDOW_S:
                self._auto_times.popleft()
            if len(self._auto_times) >= RUNAWAY_CHANGES:
                channels = any(channel for _, channel in self._auto_times)
                self.mode = "suggest"
                self._auto_times.clear()
                self._event(
                    "Automatic mode paused itself after many changes in a short time. " + (
                        "Check the mix and the channel list, then switch it back on if all is well."
                        if channels else
                        "Check the microphone and the mix, then switch it back on if all is well."),
                    "warning",
                )

    # ------------------------------------------------------------------ actions from the dashboard

    def set_mode(self, mode: str) -> tuple[bool, str]:
        if mode not in MODES:
            return False, "Unknown mode."
        with self._lock:
            if mode != self.mode:
                self.mode = mode
                self._auto_times.clear()
                self._event(f"Mode changed to {MODE_NAMES[mode]}.", "info")
        return True, ""

    def set_hands_off(self, on: bool) -> None:
        with self._lock:
            if self.guard.hands_off != on:
                self.guard.hands_off = on
                self._event(
                    "Hands off is on. The app will not change anything on the console."
                    if on else "Hands off switched off.",
                    "warning" if on else "info",
                )
        self.channel_help.sync_hands_off()  # puts the analyser back at once (not under the lock)

    def apply(self, suggestion_id: str) -> tuple[bool, str]:
        with self._lock:
            now = self._clock()
            finding = next((f for f in self._findings if f.id == suggestion_id), None)
            if finding is None:
                return False, "That suggestion is no longer current."
            if self.mode == "monitor":
                return False, "Switch to Suggest or Auto to make changes."
            if finding.param == "preset":
                return self.channel_help.apply_preset(int(finding.target[3:]), now)
            proposal = {
                "id": finding.id, "title": finding.title, "can_apply": False,
                "button": "", "note": "",
            }
            self._attach_change(proposal, finding, Origin.APPROVED, now)
            plan = proposal.get("_plan")
            if plan is None or not plan.allowed:
                return False, proposal.get("note") or "This can't be applied right now."
            self._write(proposal, plan, Origin.APPROVED, now)
            return True, ""

    def dismiss(self, suggestion_id: str) -> None:
        with self._lock:
            self._dismissed[suggestion_id] = self._clock() + DISMISS_SECONDS
            self._proposals = [p for p in self._proposals if p["id"] != suggestion_id]
            self._event("Suggestion dismissed for 5 minutes.", "info")

    def nudge(self, target_key: str, delta_db: float) -> tuple[bool, str]:
        """Move a mix's overall volume by a small amount (a person pressed a button)."""
        with self._lock:
            target = self.main if target_key == "main" else self.stream if target_key == "stream" else None
            if target is None:
                return False, "Unknown mix."
            current = self._fader_db(target)
            if current is None or self.client is None or not self.client.online:
                return False, "Can't read the console right now."
            now = self._clock()
            plan = self.guard.plan(target.fader, "fader", current,
                                   max(-3.0, min(3.0, float(delta_db))), Origin.MANUAL, now)
            if not plan.allowed:
                return False, plan.reason
            label = f"the {self._short(target)} volume"
            self._labels[target.fader] = label
            self._write(
                {"address": target.fader, "_kind": "fader", "_current": current,
                 "_label": label, "title": "Button pressed"},
                plan, Origin.MANUAL, now,
            )
            return True, ""

    def revert_all(self) -> tuple[bool, str]:
        """Put back everything the app changed. Allowed even with Hands off on."""
        with self._lock:
            client = self.client
            if not self.guard.has_reverts() or client is None:
                return False, "The app hasn't changed anything yet."
            if not client.online:  # keep the record, so it can still be put back later
                return False, "Can't reach the console, so nothing was put back."
            items = self.guard.take_reverts()
            # Gains last, so no band briefly has its old gain with a new type or frequency.
            items.sort(key=lambda item: "/eq/" in item[0] and item[0].endswith("/g"))
            for address, raw in items:
                self._record_change("manual", address, self._labels.get(address, address),
                                    self._raw(address), raw, "Put everything back")
                # Types and switches are whole numbers on the console: send them as such.
                client.set(address, raw if isinstance(raw, int) else float(raw))
            self.channel_help.forget_all()
            self._event(f"Put back {len(items)} control(s) the way they were.", "info")
            if self.mode == "auto":  # else the next readings would make the same changes again
                self.mode = "suggest"
                self._auto_times.clear()
                self._event("Put everything back done. Switched to Suggest so the app doesn't redo "
                            "its changes. Switch Auto back on when you're ready.", "warning")
            return True, ""

    def confirm_channels(self, kinds: dict[int, str], names: dict[int, str]) -> tuple[bool, str]:
        """A person confirmed (or corrected) what is on each channel.

        ``names`` are the channel names they were shown, so a stale list is refused.
        """
        with self._lock:
            return self.channel_help.confirm(kinds, names)

    def set_channel_listening(self, on: bool) -> tuple[bool, str]:
        """The Pause / Resume channel listening button."""
        with self._lock:
            self._event("Channel listening resumed." if on else
                        "Channel listening paused. The console's analyser is back as it was.", "info")
        # Not under the lock: putting the analyser back may need to read the console first.
        self.channel_help.listener.pause(not on)
        return True, ""

    def offer_fresh(self, n: int) -> tuple[bool, str]:
        """Start fresh: offer a channel's starting EQ even though it already has EQ."""
        with self._lock:
            return self.channel_help.offer_fresh(n)

    def set_scenario(self, name: str) -> tuple[bool, str]:
        if not self.simulated or not hasattr(self.source, "set_scenario"):
            return False, "Only available in simulation."
        try:
            self.source.set_scenario(name)
        except ValueError as error:
            return False, str(error)
        self._event(f"Simulated room changed to '{name}'.", "info")
        return True, ""

    # ------------------------------------------------------------------ reporting

    def _event(self, text: str, kind: str = "info") -> None:
        entry = {"time": time.time(), "text": text, "kind": kind}
        with self._lock:
            self._events.appendleft(entry)
        self._append_change_log(entry)
        self.session_log.record("event", kind=kind, text=text)

    def _append_change_log(self, entry: dict) -> None:
        """Keep a permanent record, one line of JSON per event, so what happened
        during a service can be looked at afterwards. Never allowed to cause trouble."""
        if self._change_log is None:
            return
        try:
            self._change_log.parent.mkdir(parents=True, exist_ok=True)
            line = {"time": datetime.fromtimestamp(entry["time"]).isoformat(timespec="seconds"),
                    "kind": entry["kind"], "text": entry["text"]}
            with open(self._change_log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(line) + "\n")
        except OSError:
            log.warning("could not write the change log", exc_info=True)

    def _mix_info(self, t: MixTarget) -> dict:
        fader = self._fader_db(t)
        changes = []
        for address in self.guard.touched():
            if address.startswith(t.base + "/"):
                base = self.guard.baseline(address)
                raw = self._raw(address)
                if base is None or raw is None:
                    continue
                now_db = fader_to_db(raw) if address.endswith("/fader") else eq_gain_to_db(raw)
                if abs(now_db - base) >= 0.05:
                    changes.append({
                        "what": self._labels.get(address, address),
                        "delta_db": round(now_db - base, 2),
                    })
        return {
            "key": t.key, "label": t.label,
            "fader_db": None if fader is None else round(fader, 1),
            "on": None if self._raw(t.on) is None else bool(self._raw(t.on)),
            "app_changes": changes,
        }

    def _headline(self, signal: str, online: bool, settled: bool = True) -> dict:
        if signal == "clipping":
            return {"level": "problem", "text": "The microphone is overloaded"}
        if self.client is not None and not online:
            return {"level": "attention", "text": "Can't reach the X32"}
        if signal in ("silent", "none"):
            return {"level": "attention", "text": "No sound heard"}
        # The headline is about the room; channel suggestions have their own card.
        issues = [f for f in self._findings if f.kind in ("eq", "level") and f.target == "main"]
        if issues:
            return {"level": "attention", "text": issues[0].title}
        if not settled:  # don't call the room fine before listening long enough to know
            return {"level": "neutral", "text": "Listening"}
        return {"level": "good", "text": "Sounds balanced"}

    def snapshot(self) -> dict:
        with self._lock:
            analysis = self.advisor.analysis
            calibrated = self.settings.spl_offset_db is not None
            client = self.client
            online = bool(client and client.online)
            shown = [] if self.mode == "monitor" else list(self._proposals)
            return {
                "time": time.time(),
                "mode": self.mode,
                "hands_off": self.guard.hands_off,
                "can_undo": self.guard.has_reverts(),
                "simulated": self.simulated,
                "headline": self._headline(analysis.signal, online, analysis.settled),
                "console": {
                    "configured": client is not None,
                    "online": online,
                    "host": self.settings.x32_host,
                    "model": (client.info.get("model") if client else None),
                    "name": (client.info.get("name") if client else None),
                },
                "audio": {
                    "signal": analysis.signal,
                    "settled": analysis.settled,  # until then the page judges nothing
                    "level_db": None if analysis.level_db is None else round(analysis.level_db, 1),
                    "unit": "dB SPL (A)" if calibrated else "dBFS (A), not calibrated",
                    "calibrated": calibrated,
                    "level_limit_db": self.settings.level_limit_db if calibrated else None,
                    "tolerance_db": self.settings.tolerance_db,
                    "bands": [
                        {"hz": b.hz, "label": hz_text(b.hz), "dev_db": round(b.dev_db, 1),
                         "level_db": round(b.level_db, 1), "state": b.state,
                         "word": (TOO_MUCH[b.hz] if b.state == "high"
                                  else TOO_LITTLE[b.hz] if b.state == "low" else "")}
                        for b in analysis.bands
                    ],
                },
                "mixes": [self._mix_info(self.main), self._mix_info(self.stream)],
                "suggestions": [
                    {k: v for k, v in p.items() if not k.startswith("_") and k != "address"}
                    for p in shown
                ],
                "events": list(self._events)[:30],
                "limits": self.guard.limits.to_dict(),
                "scenario": getattr(self.source, "scenario", None) if self.simulated else None,
                "channel_help": self.channel_help.snapshot(self._clock()),
            }
