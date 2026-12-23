"""Live meter and spectrum (RTA) data from the X32.

What the protocol document says (Patrick-Gilles Maillot's unofficial X32 OSC
protocol), and what this module relies on:

* A meter group is requested with ``/meters`` and the group name, for example
  ``/meters ,si "/meters/15" <time_factor>``. The console then sends a frame
  every ``50 ms x time_factor`` for about 10 seconds, so it must be renewed.
* A frame arrives as an OSC blob: ``int32 count`` (little-endian) followed by
  the data. Most groups carry ``count`` little-endian ``float32`` values.
* Level values are linear amplitude: 1.0 is digital full scale.
* ``/meters/1``  : 96 floats = 32 input levels, 32 gate gain reductions,
  32 dynamics gain reductions.
* ``/meters/2``  : 49 floats = 16 bus, 6 matrix, 2 main L/R, 1 mono, then
  dynamics gain reductions.
* ``/meters/15`` : the RTA. ``count`` is 50 words holding 100 little-endian
  signed 16-bit values; level in dB = value / 256 (range -128 to 0). The 100
  bins run from 20 Hz to 18.66 kHz, spaced logarithmically.

The document is inconsistent about the exact argument types of the
``/meters`` request and nobody on the public internet seems to have
confirmed them on a physical console from this document alone. So the
feed tries the documented forms in turn until frames arrive, and keeps
using the one that works.
"""

from __future__ import annotations

import logging
import math
import struct
import threading
import time
from typing import Callable, Optional

log = logging.getLogger(__name__)

INPUTS = "/meters/1"
MIXES = "/meters/2"
RTA = "/meters/15"

RTA_BINS = 100
RTA_FIRST_HZ = 20.0
RTA_LAST_HZ = 18660.0
RTA_FREQS = [
    RTA_FIRST_HZ * (RTA_LAST_HZ / RTA_FIRST_HZ) ** (i / (RTA_BINS - 1)) for i in range(RTA_BINS)
]
RTA_FLOOR_DB = -128.0

# Index of things inside /meters/2
BUS_FIRST, MATRIX_FIRST, MAIN_L, MAIN_R, MONO = 0, 16, 22, 23, 24
# Index of things inside /meters/1
INPUT_FIRST, GATE_GR_FIRST, DYN_GR_FIRST = 0, 32, 64

DB_FLOOR = -90.0
RENEW_SECONDS = 5.0
RETRY_FORM_SECONDS = 2.5
STALE_SECONDS = 2.0


def amp_to_db(value: float) -> float:
    """Linear amplitude (1.0 = full scale) to dB, with a floor instead of minus infinity."""
    if not value or value <= 1e-4 or math.isnan(value):
        return DB_FLOOR
    return max(DB_FLOOR, 20.0 * math.log10(value))


def split_blob(blob: bytes) -> tuple[int, bytes]:
    """Return (count, data) from a meter blob.

    OSC libraries normally strip the blob's own length prefix, leaving
    ``int32 LE count`` then data. A leading big-endian length is tolerated too.
    """
    if len(blob) >= 4:
        (count,) = struct.unpack("<i", blob[:4])
        if count >= 0 and len(blob) == 4 + 4 * count:
            return count, blob[4:]
    if len(blob) >= 8:
        (length,) = struct.unpack(">i", blob[:4])
        (count,) = struct.unpack("<i", blob[4:8])
        if length == len(blob) - 4 and count >= 0 and len(blob) == 8 + 4 * count:
            return count, blob[8:]
    raise ValueError("unrecognised meter blob")


def decode_floats(blob: bytes) -> list[float]:
    count, data = split_blob(blob)
    return list(struct.unpack(f"<{count}f", data))


def decode_rta(blob: bytes) -> list[float]:
    """RTA levels in dB, one per bin of ``RTA_FREQS``."""
    count, data = split_blob(blob)
    values = struct.unpack(f"<{count * 2}h", data)
    return [max(RTA_FLOOR_DB, v / 256.0) for v in values[:RTA_BINS]]


def encode_floats(values: list[float]) -> bytes:
    return struct.pack("<i", len(values)) + struct.pack(f"<{len(values)}f", *values)


def encode_rta(db_values: list[float]) -> bytes:
    shorts = [int(max(RTA_FLOOR_DB, min(0.0, v)) * 256.0) for v in db_values]
    return struct.pack("<i", len(shorts) // 2) + struct.pack(f"<{len(shorts)}h", *shorts)


# The /meters request, in the forms the protocol document shows. Tried in order.
REQUEST_FORMS: list[Callable[[str, int], tuple]] = [
    lambda group, factor: ("/meters", group, factor),  # ,si
    lambda group, factor: ("/meters", group),  # ,s
    lambda group, factor: ("/meters", group, 0, 0, factor),  # ,siii
]


class MeterFeed:
    """Keeps the console's meter groups subscribed and remembers the latest frames."""

    def __init__(
        self,
        send: Callable[..., None],
        groups: tuple[str, ...] = (INPUTS, MIXES, RTA),
        time_factor: int = 2,
    ) -> None:
        self._send = send
        self.groups = groups
        self.time_factor = time_factor
        self.form = 0
        self.form_confirmed = False
        self._frames: dict[str, tuple[object, float]] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_any = 0.0

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    # ------------------------------------------------------------------ incoming

    def on_meter(self, address: str, blob: bytes) -> None:
        try:
            frame = decode_rta(blob) if address == RTA else decode_floats(blob)
        except (ValueError, struct.error):
            return
        now = time.monotonic()
        with self._lock:
            self._frames[address] = (frame, now)
            self._last_any = now
            if not self.form_confirmed:
                self.form_confirmed = True
                log.info("Meter subscription form %d works", self.form)

    def frame(self, group: str) -> Optional[list]:
        """The latest frame for a group, or None if there isn't a recent one."""
        entry = self.latest(group)
        return None if entry is None else entry[0]

    def latest(self, group: str) -> Optional[tuple[list, float]]:
        """The latest frame and when it arrived (``time.monotonic()``), or None if not recent."""
        with self._lock:
            entry = self._frames.get(group)
        if entry is None or time.monotonic() - entry[1] > STALE_SECONDS:
            return None
        return entry  # type: ignore[return-value]

    @property
    def receiving(self) -> bool:
        return time.monotonic() - self._last_any < STALE_SECONDS

    # ------------------------------------------------------------------ outgoing

    def _subscribe_all(self) -> None:
        build = REQUEST_FORMS[self.form]
        for group in self.groups:
            try:
                self._send(*build(group, self.time_factor))
            except (OSError, RuntimeError):  # network down, or the client was closed
                return

    def _run(self) -> None:
        waited = 0.0
        while not self._stop.is_set():
            self._subscribe_all()
            self._stop.wait(1.0 if not self.form_confirmed else RENEW_SECONDS)
            if self._stop.is_set():
                return
            if not self.form_confirmed:
                waited += 1.0
                if waited >= RETRY_FORM_SECONDS:  # nothing came back: try the next form
                    self.form = (self.form + 1) % len(REQUEST_FORMS)
                    waited = 0.0
            elif not self.receiving:
                self.form_confirmed = False  # the console went quiet; look again
