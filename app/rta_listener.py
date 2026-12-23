"""Borrow the console's analyser to listen to one channel at a time.

The X32 has a single real-time analyser (RTA). While channel help is on, this
points it at each channel in turn (post EQ), averages a few seconds of frames
and hands the reading back. The console's own setting is saved first and put
back afterwards. A person always wins: if they pick another spectrum, the saved
setting is forgotten and nothing is borrowed for a while.

One lock guards the state. It is never held while waiting for the console to
answer, because the client's receive thread delivers ``console_reported``.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from typing import Callable, Optional

from ai.channel_judge import group_rta
from app.channel_bank import RTA_POSITION, RTA_SOURCE
from mixer import x32_meters as xm
from mixer.x32_client import OFFLINE_AFTER_SECONDS, X32Client

log = logging.getLogger(__name__)

POST_EQ = 1
READ_TIMEOUT = 0.5
# A dropped console is only noticed after OFFLINE_AFTER_SECONDS, so it may not
# have received anything sent during that time.
UNCONFIRMED_SECONDS = OFFLINE_AFTER_SECONDS + 10.0
# After the console's analyser setting could not be read, wait this long before
# asking again, so a tick never waits on the console every time.
UNREADABLE_RETRY_SECONDS = 30.0


class RtaListener:
    def __init__(
        self,
        get_client: Callable[[], Optional[X32Client]],
        get_feed: Callable[[], Optional[xm.MeterFeed]],
        settle_s: float = 1.5,
        dwell_s: float = 4.0,
        resume_after_s: float = 180.0,
    ) -> None:
        self._get_client = get_client
        self._get_feed = get_feed
        self.settle_s = settle_s
        self.dwell_s = dwell_s
        self.resume_after_s = resume_after_s

        self._lock = threading.Lock()
        self._saved: Optional[tuple[int, int]] = None  # (source, position); set while borrowing
        self._sent: list[tuple[float, int]] = []  # (when, source) set during this borrow
        # (sources we may have left the console on, the setting to put back)
        self._left: Optional[tuple[set[int], tuple[int, int]]] = None
        self._restore_due = False  # _left could not be put back yet
        self._reading = False  # checking the console before a delayed restore
        self._lost = False  # the console dropped off while borrowing
        self._channel: Optional[int] = None  # being visited, or next in line
        self._started: Optional[float] = None  # start of the current visit
        self._heard_from = 0.0  # time.monotonic() from which frames belong to this visit
        self._frames: list[list[float]] = []
        self._wanted = False  # the last tick had channels to listen to
        self._unreadable_until: Optional[float] = None  # don't read the setting again before
        self._button = False
        self._hands_off = False
        self._hold_until: Optional[float] = None
        self._generation = 0  # bumped by anything that makes an ongoing read stale

    # ------------------------------------------------------------------ the loop

    def tick(self, now: float, channels: list[int]) -> Optional[tuple[int, list[float]]]:
        """Carry the visits on. Returns (channel, reading) when a visit finishes."""
        client = self._get_client()
        with self._lock:
            self._wanted = bool(channels)
            if client is None or not client.online:
                if self._saved is not None:
                    self._lost = True
                    self._started = None
                return None
            restore_due = self._restore_due
            waiting = self._unreadable_until is not None and now < self._unreadable_until
        if restore_due:  # comes first, even while paused or with Hands off on
            if not waiting and not self._finish_restore(client):
                self._unreadable(now)
            return None

        with self._lock:
            if self._blocked(now) is not None:
                return None
            need_read = self._lost or (self._saved is None and bool(channels))
            generation = self._generation

        if need_read:
            if waiting:
                return None
            current = self._read(client)
            if current is None:
                self._unreadable(now)
                return None
            with self._lock:
                self._unreadable_until = None
                if generation != self._generation:
                    return None
                self._adopt(current)

        if not channels:
            self.release()
            return None

        with self._lock:
            if generation != self._generation or self._saved is None or self._lost:
                return None
            if self._channel not in channels:
                self._channel = channels[0]
                self._started = None
            if self._started is None:
                self._visit(client, now)
                return None
            elapsed = now - self._started
            if elapsed < self.settle_s:
                return None
            feed = self._get_feed()
            latest = None if feed is None else feed.latest(xm.RTA)
            # Only frames that arrived after the analyser settled on this channel: an
            # older one may be of the channel before.
            if latest is not None and latest[1] >= self._heard_from:
                self._frames.append(latest[0])
            if elapsed < self.settle_s + self.dwell_s:
                return None
            result = None
            if self._frames:
                result = (self._channel, group_rta(_power_average(self._frames)))
            self._channel = channels[(channels.index(self._channel) + 1) % len(channels)]
            self._visit(client, now)
            return result

    # ------------------------------------------------------------------ people

    def pause(self, on: bool) -> None:
        """The Pause button."""
        with self._lock:
            self._button = bool(on)
            self._generation += 1
        if on:
            self.release()

    def hands_off(self, on: bool) -> None:
        """Hands off: put the setting back at once, then borrow nothing."""
        with self._lock:
            self._hands_off = bool(on)
            self._generation += 1
        if on:
            self.release()

    def person_used_rta(self, now: float) -> None:
        """Someone chose a spectrum: leave it as they set it and wait.

        Only if the app is using the analyser or about to: with nothing to listen
        to (Watch, or no confirmed channels) there is nothing to pause.
        """
        with self._lock:
            if self._saved is not None or self._restore_due or self._wanted:
                self._person(now)

    def console_reported(self, address: str, value: int, now: float) -> None:
        """The console sent its analyser source or position."""
        with self._lock:
            if self._restore_due and not self._reading:
                ours = self._left[0]
            elif self._saved is not None and not self._lost and self._sent:
                # Only the last one: an earlier channel may be a person's choice,
                # and readings would be of the wrong channel either way.
                ours = {self._sent[-1][1]}
            else:
                return
            if address == RTA_SOURCE:
                if value in ours:
                    return
            elif address != RTA_POSITION or value == POST_EQ:
                return
            self._person(now)

    # ------------------------------------------------------------------ release

    def release(self, restore: bool = True) -> None:
        """Stop borrowing and, unless told not to, put the console's setting back.

        If the console cannot be reached the restore is tried once, in case
        this is the engine stopping, and kept for the next tick that can.
        """
        client = self._get_client()
        with self._lock:
            self._generation += 1
            self._started = None
            if not restore:
                self._restore_due = False
                self._forget()
                return
            online = client is not None and client.online
            if self._saved is not None:
                if online and not self._lost:
                    self._restore(client, self._saved)
                    return
                # Also remembered so a borrowed channel is never saved as the setting.
                self._left = ({s for _, s in self._sent}, self._saved)
                self._restore_due = True
                self._forget()
            if not self._restore_due:
                return
            if not online:
                log.warning("Cannot reach the console to put its analyser back yet")
                if client is not None:
                    self._write_setting(client, self._left[1])
                return
        self._finish_restore(client)

    def _finish_restore(self, client: X32Client) -> bool:
        """Back after a drop: restore only if the console is still where we left it.

        Returns False if the console's setting could not be read.
        """
        with self._lock:
            self._reading = True
        current = self._read(client)
        with self._lock:
            self._reading = False
            if current is None:
                return False
            self._unreadable_until = None
            # Not due any more if a person chose a spectrum meanwhile.
            if not self._restore_due:
                return True
            sources, saved = self._left
            self._restore_due = False
            self._left = None
            if current[0] in sources:
                self._restore(client, saved)
            return True

    @property
    def borrowing(self) -> bool:
        """Whether the console's analyser setting is the app's, or still to be put back."""
        with self._lock:
            return self._saved is not None or self._restore_due

    def state(self, now: float) -> dict:
        client = self._get_client()
        with self._lock:
            paused = self._blocked(now)
            if paused is None and (client is None or not client.online):
                paused = "offline"
            if (paused is None and (self._wanted or self._restore_due)
                    and self._unreadable_until is not None and now < self._unreadable_until):
                paused = "unreadable"
            listening = paused is None and self._started is not None
            resume = None
            if paused == "spectrum":
                resume = math.ceil(self._hold_until - now)
            return {
                "listening": listening,
                "channel": self._channel if listening else None,
                "paused": paused,
                "resume_in_s": resume,
            }

    # ------------------------------------------------------------------ internals (lock held)

    def _blocked(self, now: float) -> Optional[str]:
        if self._hands_off:
            return "hands_off"
        if self._button:
            return "button"
        if self._hold_until is not None and now < self._hold_until:
            return "spectrum"
        return None

    def _unreadable(self, now: float) -> None:
        with self._lock:
            self._unreadable_until = now + UNREADABLE_RETRY_SECONDS

    def _person(self, now: float) -> None:
        self._generation += 1
        if self._saved is not None:
            # The console may still be on a channel of ours (only pre/post was
            # changed, or a write was lost): never save that as the setting.
            self._left = ({s for _, s in self._sent}, self._saved)
        self._forget()
        self._restore_due = False
        self._hold_until = now + self.resume_after_s

    def _forget(self) -> None:
        self._saved = None
        self._sent = []
        self._lost = False
        self._started = None

    def _adopt(self, current: tuple[int, int]) -> None:
        """Take what the console says now into account, before borrowing."""
        if self._lost:
            self._lost = False
            self._started = None
            if current[0] in {s for _, s in self._sent}:
                return  # still where we left it: keep what we saved
            self._saved = current
            self._sent = []
        elif self._saved is None:
            if self._left is not None and current[0] in self._left[0]:
                # Still on a channel we borrowed: that is not a setting to keep.
                source, position = self._left[1]
                current = (source, position if current[1] == POST_EQ else current[1])
            self._left = None
            self._restore_due = False
            self._saved = current
            self._sent = []

    def _visit(self, client: X32Client, now: float) -> None:
        source = 1 + self._channel
        self._started = now
        # The meter feed stamps frames with time.monotonic(), which is what the engine's clock is.
        self._heard_from = time.monotonic() + self.settle_s
        self._frames = []
        self._sent = [(t, s) for t, s in self._sent if now - t < UNCONFIRMED_SECONDS]
        self._sent.append((now, source))
        self._write(client, RTA_POSITION, POST_EQ)
        self._write(client, RTA_SOURCE, source)

    def _restore(self, client: X32Client, saved: tuple[int, int]) -> None:
        self._write_setting(client, saved)
        self._forget()

    def _write_setting(self, client: X32Client, saved: tuple[int, int]) -> None:
        self._write(client, RTA_SOURCE, saved[0])
        self._write(client, RTA_POSITION, saved[1])

    # ------------------------------------------------------------------ console

    @staticmethod
    def _write(client: X32Client, address: str, value: int) -> None:
        try:
            client.set(address, value)
        except (OSError, RuntimeError):
            log.warning("Could not set %s on the console", address, exc_info=True)

    @staticmethod
    def _read(client: X32Client) -> Optional[tuple[int, int]]:
        """The console's analyser (source, position). Call without the lock."""
        try:
            source = client.get(RTA_SOURCE, timeout=READ_TIMEOUT)
            position = client.get(RTA_POSITION, timeout=READ_TIMEOUT)
            # Replies also reach console_reported, on the receive thread. One more
            # round trip makes sure that has happened before anything is set.
            client.get("/info", timeout=READ_TIMEOUT)
            if not source or not position:
                return None
            return int(source[0]), int(position[0])
        except (OSError, RuntimeError, TypeError, ValueError):
            log.warning("Could not read the console's analyser setting", exc_info=True)
            return None


def _power_average(frames: list[list[float]]) -> list[float]:
    """Average dB frames bin by bin, as power."""
    return [10.0 * math.log10(sum(10.0 ** (v / 10.0) for v in bins) / len(frames))
            for bins in zip(*frames)]
