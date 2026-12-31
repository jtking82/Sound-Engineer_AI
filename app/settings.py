"""User settings, saved as a small JSON file.

The file lives in ``~/.config/church-sound-ai/settings.json`` (or in the
folder named by the ``CSAI_CONFIG_DIR`` environment variable). Anything
missing or invalid falls back to a safe default, so a damaged file can
never stop the app starting.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Optional

MODES = ("monitor", "suggest", "auto")
VERSION = 2
# Defaults that version 1 files hold, because save() writes every field.
OLD_DEFAULTS = {"tolerance_db": (5.0, 6.0), "persist_seconds": (10.0, 20.0)}


def config_path() -> Path:
    base = os.environ.get("CSAI_CONFIG_DIR")
    folder = Path(base) if base else Path.home() / ".config" / "church-sound-ai"
    return folder / "settings.json"


@dataclass
class Settings:
    # Console
    x32_host: str = ""  # IP address of the X32; empty until set up
    stream_matrix: int = 1  # the matrix that feeds OBS
    # Microphone
    mic_device: Optional[int] = None  # None = system default
    spl_offset_db: Optional[float] = None  # dBFS to dB SPL; None = not calibrated
    # Behaviour
    mode: str = "monitor"
    level_limit_db: float = 92.0  # only used once calibrated
    tolerance_db: float = 6.0
    persist_seconds: float = 20.0
    averaging_seconds: float = 30.0  # how much of the recent sound is judged
    target_db: Optional[list[float]] = None  # 8 bands, 63 Hz .. 8 kHz; None = default
    # Safety limits (see ai/safety.py)
    auto_step_db: float = 1.0
    approved_step_db: float = 3.0
    min_interval_s: float = 8.0
    eq_max_cut_db: float = 4.0
    eq_max_boost_db: float = 2.0
    fader_max_down_db: float = 6.0
    fader_max_up_db: float = 2.0
    auto_boost: bool = False
    # Web page
    port: int = 8080
    access_pin: str = ""  # if set, changing anything requires this PIN
    # File format
    settings_version: int = VERSION

    def validate(self) -> "Settings":
        """Replace anything out of range with its default."""
        d = Settings()
        if self.mode not in MODES:
            self.mode = d.mode
        if not isinstance(self.stream_matrix, int) or not 1 <= self.stream_matrix <= 6:
            self.stream_matrix = d.stream_matrix
        for name, lo, hi in [
            ("level_limit_db", 60.0, 120.0), ("tolerance_db", 2.0, 12.0),
            ("persist_seconds", 1.0, 120.0), ("averaging_seconds", 5.0, 120.0),
            ("auto_step_db", 0.25, 2.0),
            ("approved_step_db", 0.5, 6.0), ("min_interval_s", 1.0, 120.0),
            ("eq_max_cut_db", 0.0, 12.0), ("eq_max_boost_db", 0.0, 6.0),
            ("fader_max_down_db", 0.0, 20.0), ("fader_max_up_db", 0.0, 6.0),
        ]:
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not lo <= value <= hi:
                setattr(self, name, getattr(d, name))
        if self.spl_offset_db is not None and not isinstance(self.spl_offset_db, (int, float)):
            self.spl_offset_db = None
        target = self.target_db
        if target is not None and not (
            isinstance(target, list) and len(target) == 8
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and -15.0 <= v <= 15.0 for v in target)
        ):
            self.target_db = None
        if not isinstance(self.settings_version, int):
            self.settings_version = VERSION
        if not isinstance(self.port, int) or not 1 <= self.port <= 65535:
            self.port = d.port
        self.x32_host = str(self.x32_host or "").strip()
        self.access_pin = str(self.access_pin or "")
        self.auto_boost = bool(self.auto_boost)
        return self

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        # Look at the file itself: a missing version must not read as the current one.
        version = data.get("settings_version")
        if not isinstance(version, int) or version < VERSION:
            for name, (old, new) in OLD_DEFAULTS.items():
                if values.get(name) == old:
                    values[name] = new
            values["settings_version"] = VERSION
        return cls(**values).validate()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def public_dict(self) -> dict[str, Any]:
        """Safe to send to the web page: never includes the PIN itself."""
        d = self.to_dict()
        d["access_pin"] = bool(self.access_pin)
        return d


def load(path: Optional[Path] = None) -> Settings:
    path = path or config_path()
    try:
        return Settings.from_dict(json.loads(path.read_text()))
    except (OSError, ValueError, TypeError):
        return Settings().validate()


def save(settings: Settings, path: Optional[Path] = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings.to_dict(), indent=2))
    os.replace(tmp, path)  # atomic, so a crash can't leave a half-written file
    try:
        os.chmod(path, 0o600)  # may contain the PIN
    except OSError:
        pass
