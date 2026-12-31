"""The session log: what the room sounded like, what was suggested and what changed.

One file per run of the app, one JSON object per line, written and flushed as
things happen, so whatever happened before a crash or a power cut is in it.
The format is documented in the logs repository's README, which must stay in
step with it.

Recording must never disturb the app: nothing here raises, and if the file
can't be written, logging switches itself off. The PIN, logins, keys and
network addresses are never written.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

VERSION = 1

log = logging.getLogger(__name__)

_ADDRESS = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# Free text that may name the console or a device on the network.
_FREE_TEXT = {"event": "text", "error": "message"}
# The controls a person can use, and what each is called in the log.
ACTIONS = {name: name for name in (
    "mode", "hands_off", "dismiss", "nudge", "revert", "scenario", "settings", "channel_setup",
    "channel_listen", "channel_fresh", "channel", "mix", "gain", "gain_unlock", "rta_source",
    "service_step", "rta_pos")}
ACTIONS["apply"] = "approve"
# Only these parts of a request are kept, so nothing secret can ride along.
_DETAILS = ("mode", "on", "id", "target", "delta_db", "name", "n", "param", "value", "key",
            "kinds", "source", "post", "step")
_SETTINGS_DETAILS = ("stream_matrix", "mic_device", "spl_offset_db", "level_limit_db", "tolerance_db",
                     "persist_seconds", "auto_step_db", "approved_step_db", "min_interval_s",
                     "eq_max_cut_db", "eq_max_boost_db", "fader_max_down_db", "fader_max_up_db",
                     "auto_boost")
_APP_LOGGERS = {"app", "ai", "audio", "mixer", "planning_center", "__main__"}


def _local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clean(value):
    """``value`` with anything JSON can't hold made safe."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if value is None or isinstance(value, (str, int)):
        return value
    return str(value)


class SessionLog:
    def __init__(self, folder: Optional[Path], clock: Callable[[], float] = time.time,
                 now_iso: Optional[Callable[[], str]] = None) -> None:
        self.path: Optional[Path] = None  # the open file; None when logging is off
        self._file = None
        self._clock = clock
        self._now_iso = now_iso or _local_iso
        self._lock = threading.RLock()
        self._counts: Counter = Counter()
        self._failed = False
        self._on_failure: Optional[Callable[[], None]] = None
        self._started = clock()
        if folder is not None:
            self._open(Path(folder))

    @classmethod
    def disabled(cls) -> "SessionLog":
        return cls(None)

    def _open(self, folder: Path) -> None:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            when = datetime.fromtimestamp(self._started)
            while True:  # a second start within the same second takes the next name
                path = folder / f"{when:%Y-%m-%d_%H%M%S}.jsonl"
                try:
                    self._file = open(path, "x", encoding="utf-8")
                    break
                except FileExistsError:
                    when += timedelta(seconds=1)
            self.path = path
        except Exception:
            self._give_up()

    def on_failure(self, callback: Callable[[], None]) -> None:
        """Call ``callback`` once if the log can't be written (at once if that has happened)."""
        with self._lock:
            self._on_failure = callback
            failed = self._failed
        if failed:
            callback()

    def _give_up(self) -> None:
        with self._lock:
            handle, self._file, self.path = self._file, None, None
            self._failed = True
            callback = self._on_failure
        try:
            if handle is not None:
                handle.close()
        except Exception:
            pass
        log.warning("could not write the session log; not recording", exc_info=True)
        if callback is not None:
            callback()  # without our lock: it takes the engine's

    def record(self, type: str, /, **fields) -> None:
        if self._file is None:
            return
        try:
            text = _FREE_TEXT.get(type)
            if text and isinstance(fields.get(text), str):
                fields[text] = _ADDRESS.sub("(address)", fields[text])
            line = json.dumps({"v": VERSION, "t": self._now_iso(), "type": type, **_clean(fields)})
        except Exception:  # one bad line is dropped; the file is fine
            log.debug("could not make a session log line", exc_info=True)
            return
        try:
            with self._lock:
                if self._file is None:
                    return
                self._file.write(line + "\n")
                self._file.flush()
                self._counts[type] += 1
        except Exception:
            self._give_up()

    def record_action(self, action: str, body: dict) -> None:
        """A person used a control in the app."""
        what = ACTIONS.get(action)
        if what is None:
            return
        keep = _SETTINGS_DETAILS if action == "settings" else _DETAILS
        self.record("action", what=what, details={k: body[k] for k in keep if k in body})

    def close(self, counts_extra: Optional[dict] = None) -> None:
        with self._lock:
            if self._file is None:
                return
            counts = {**self._counts, **(counts_extra or {})}
            self.record("stop", duration_s=round(self._clock() - self._started, 1), counts=counts)
            handle, self._file, self.path = self._file, None, None
        try:
            if handle is not None:
                handle.close()
        except Exception:
            log.warning("could not close the session log", exc_info=True)


class _LogHandler(logging.Handler):
    """The app's warnings and errors, as ``error`` lines."""

    def __init__(self, session_log: SessionLog) -> None:
        super().__init__(logging.WARNING)
        self._session_log = session_log

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.split(".")[0] not in _APP_LOGGERS:
            return
        try:
            message = record.getMessage()
            error = record.exc_info[1] if record.exc_info else None
            if error is not None:
                message += f" ({type(error).__name__}: {error})"
            self._session_log.record("error", where=record.name, message=message[:2000])
        except Exception:
            self.handleError(record)


def install_log_handler(session_log: SessionLog) -> logging.Handler:
    """Send the app's warnings and errors to the log. Remove it from the root logger when done."""
    handler = _LogHandler(session_log)
    logging.getLogger().addHandler(handler)
    return handler
