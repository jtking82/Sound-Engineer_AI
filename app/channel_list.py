"""Which instrument is on each channel, as confirmed by a volunteer.

The app guesses from the console's channel names, and a person confirms the
guesses once. The answers are kept in ``channels.json`` beside the settings
file. This module does no console I/O: the caller passes in the names, the
stereo links and the playback channels it has read.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from ai.instruments import LEAVE_ALONE, Instrument, guess_instrument
from app.settings import config_path

log = logging.getLogger(__name__)


def channels_path() -> Path:
    return config_path().parent / "channels.json"


@dataclass
class ChannelEntry:
    n: int  # channel number; the odd one for a linked pair
    name: str
    kind: str  # instrument id
    guessed: str  # what the name alone suggests
    confirmed: bool
    playback: bool
    partner: Optional[int]  # the other channel of a linked pair


class ChannelList:
    def __init__(self, path: Path, instruments: dict[str, Instrument]):
        self.path = Path(path)
        self.instruments = instruments
        self._saved = self._load()
        self._entries: dict[int, ChannelEntry] = {}
        self._names: dict[int, str] = {}

    def update(self, names: dict[int, str], linked: set[int],
               playback: set[int]) -> bool:
        """Take in what the console says now. True if anything changed.

        ``linked`` holds the odd channel of each linked pair.
        """
        entries = {}
        for n in sorted(set(names) | linked):
            if n - 1 in linked:
                continue  # covered by the odd channel's entry
            name = names.get(n, "")
            partner = n + 1 if n in linked else None
            is_playback = n in playback or partner in playback
            guessed = guess_instrument(name, self.instruments)
            saved = self._saved.get(str(n))
            record = _record(name, None if partner is None
                             else names.get(partner, ""))
            # Every name must match, and a pair's record never fits a single
            # channel (nor the other way round).
            confirmed = saved is not None and record == {
                k: v for k, v in saved.items() if k != "kind"}
            kind = saved["kind"] if confirmed else guessed
            if is_playback:
                kind, confirmed = LEAVE_ALONE, True
            entries[n] = ChannelEntry(n, name, kind, guessed, confirmed,
                                      is_playback, partner)
        changed = entries != self._entries
        self._entries, self._names = entries, dict(names)
        return changed

    def entries(self) -> list[ChannelEntry]:
        return list(self._entries.values())

    def entry_for(self, n: int) -> Optional[ChannelEntry]:
        entry = self._entries.get(n)
        if entry is None:
            entry = self._entries.get(n - 1)
            if entry is not None and entry.partner != n:
                entry = None
        return entry

    def members(self, n: int) -> list[int]:
        entry = self.entry_for(n)
        if entry is None or entry.partner is None:
            return [n]
        return [entry.n, entry.partner]

    def helped_kind(self, n: int) -> str:
        """The instrument the app may act on, else Leave alone."""
        entry = self.entry_for(n)
        if entry is None or entry.playback or not entry.confirmed:
            return LEAVE_ALONE
        return entry.kind

    @property
    def needs_setup(self) -> bool:
        return any(e.name and not e.playback and not e.confirmed
                   for e in self._entries.values())

    def confirm(self, kinds: dict[int, str]) -> tuple[bool, str]:
        """Apply the given kinds, confirm every channel and save.

        Nothing changes if any item is refused or the file can't be written.
        """
        chosen: dict[int, str] = {}
        for n, kind in kinds.items():
            entry = self.entry_for(n)
            if entry is None:
                return False, f"There is no channel {n}."
            if kind not in self.instruments:
                return False, f"Unknown instrument for channel {n}: {kind}"
            if entry.playback and kind != LEAVE_ALONE:
                return False, f"Channel {n} is a playback channel, so it is left alone."
            if chosen.setdefault(entry.n, kind) != kind:
                return False, f"Linked channels {entry.n} and {entry.partner} must match."

        entries = {n: replace(e, kind=chosen.get(n, e.kind), confirmed=True)
                   for n, e in self._entries.items()}
        saved = dict(self._saved)
        for n, e in entries.items():
            # A playback channel keeps what was saved for its live input.
            if not e.playback:
                partner_name = (None if e.partner is None
                                else self._names.get(e.partner, ""))
                saved[str(n)] = {**_record(e.name, partner_name), "kind": e.kind}
        try:
            self._save(saved)
        except OSError as error:
            log.warning("Could not save %s: %s", self.path, error)
            return False, "Could not save the channel list."
        self._saved, self._entries = saved, entries
        return True, ""

    def _load(self) -> dict[str, dict[str, str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {number: {**_record(item["name"], item.get("partner_name")),
                             "kind": item["kind"]}
                    for number, item in data["channels"].items()
                    if item["kind"] in self.instruments}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            log.warning("Ignoring unreadable %s: %s", self.path, error)
            return {}

    def _save(self, saved: dict[str, dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "channels": saved}, indent=2),
                       encoding="utf-8")
        os.replace(tmp, self.path)  # atomic, so a crash can't leave half a file


def _record(name: str, partner_name: Optional[str]) -> dict[str, str]:
    """The names a saved entry belongs to; ``partner_name`` only for a pair."""
    if partner_name is None:
        return {"name": str(name)}
    return {"name": str(name), "partner_name": str(partner_name)}
