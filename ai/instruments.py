"""What each kind of instrument or microphone should get from its channel EQ.

The values live in ``instruments.json``: a gentle starting preset and the
tonal shape to listen for. This module loads and checks them, and guesses
what is on a channel from its name. It does not talk to the console.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from audio.bands import BAND_CENTERS

LEAVE_ALONE = "leave_alone"
DEFAULT_PATH = Path(__file__).with_name("instruments.json")


@dataclass(frozen=True)
class PresetBand:
    band: int  # EQ band on the channel, 1-4
    type: int  # X32 EQ type: 0 low cut, 1 low shelf, 2 parametric,
    #            3 vintage, 4 high shelf, 5 high cut
    hz: float
    gain_db: float
    q: float


@dataclass(frozen=True)
class Instrument:
    id: str
    label: str
    keywords: tuple[str, ...]
    lowcut_hz: Optional[float]
    bands: tuple[PresetBand, ...]
    judge_from_hz: int
    judge_to_hz: int
    target_db: dict[int, float]  # relative levels; only the shape matters
    phrases: tuple[str, ...] = ()  # words that must appear together, in order


def load_instruments(path: Optional[Path] = None) -> dict[str, Instrument]:
    """Read the instrument list, refusing anything outside the safe limits."""
    data = json.loads(Path(path or DEFAULT_PATH).read_text(encoding="utf-8"))
    instruments = {}
    for entry in data["instruments"]:
        name = entry.get("label") or entry.get("id") or "unnamed instrument"
        try:
            instrument = _instrument(entry)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{name}: {error}") from error
        instruments[instrument.id] = instrument
    instruments[LEAVE_ALONE] = Instrument(
        id=LEAVE_ALONE, label="Leave alone",
        keywords=tuple(data["leave_alone_keywords"]),
        lowcut_hz=None, bands=(), judge_from_hz=0, judge_to_hz=0, target_db={})
    return instruments


def _instrument(entry: dict) -> Instrument:
    bands = tuple(PresetBand(**band) for band in entry["bands"])
    lowcut = entry["lowcut_hz"]
    low, high = entry["judge_from_hz"], entry["judge_to_hz"]
    target = {int(hz): float(db) for hz, db in entry["target_db"].items()}

    _require(len(bands) <= 3, "more than 3 preset bands")
    _require(len({b.band for b in bands}) == len(bands), "a band number is used twice")
    for b in bands:
        _require(b.band in (1, 2, 3, 4), "band number must be 1 to 4")
        _require(b.type in range(6), "band type must be 0 to 5")
        _require(20 <= b.hz <= 20000, "frequency must be 20 to 20000 Hz")
        _require(-4 <= b.gain_db <= 2, "gain must be between -4 and +2 dB")
        _require(0.3 <= b.q <= 10, "q must be 0.3 to 10")
    _require(lowcut is None or 20 <= lowcut <= 400, "low cut must be 20 to 400 Hz")
    _require(low < high, "judge_from_hz must be below judge_to_hz")
    _require(sorted(target) == [c for c in BAND_CENTERS if low <= c <= high],
             "target_db must cover exactly the judged octaves")

    return Instrument(
        id=entry["id"], label=entry["label"], keywords=tuple(entry["keywords"]),
        phrases=tuple(entry.get("phrases", ())),
        lowcut_hz=lowcut, bands=bands, judge_from_hz=low, judge_to_hz=high,
        target_db=dict(sorted(target.items())))


def _require(ok: bool, problem: str) -> None:
    if not ok:
        raise ValueError(problem)


def guess_instrument(name: str, instruments: dict[str, Instrument]) -> str:
    """Best guess from a channel name. A person still has to confirm it."""
    tokens = _words(name)
    # Leave alone wins over everything: "Vox Trk" is a track, not a singer.
    leave = instruments[LEAVE_ALONE]
    if _has_keyword(tokens, leave):
        return leave.id
    # Phrases next: "Lead Gtr" is a guitar, although "lead" means a singer.
    for instrument in instruments.values():
        for phrase in instrument.phrases:
            words = _words(phrase)
            if any(tokens[i:i + len(words)] == words for i in range(len(tokens))):
                return instrument.id
    for instrument in instruments.values():
        if _has_keyword(tokens, instrument):
            return instrument.id
    return LEAVE_ALONE


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def _has_keyword(tokens: list[str], instrument: Instrument) -> bool:
    return any(t == keyword or (len(keyword) >= 4 and t.startswith(keyword))
               for keyword in instrument.keywords for t in tokens)
