"""A channel's EQ and low cut: reading it, telling whether it is flat, and the
writes that give it an instrument's starting preset.

Nothing here talks to the console. The caller passes in raw console values and
sends the returned :class:`Write`\\ s through the safety guard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from ai.advisor import hz_text
from ai.instruments import LEAVE_ALONE, Instrument
from mixer import x32_channels as xc
from mixer.x32_values import eq_freq_to_hz, eq_gain_to_db

# A band gain this close to 0 dB counts as flat.
FLAT_DB = 0.25

_LOW_CUT, _EQ = "Low cut", "EQ"
# Band types that filter whatever their gain is.
_CUT_TYPES = (xc.EQ_TYPE_LCUT, xc.EQ_TYPE_HCUT)


@dataclass
class BandState:
    type: int
    hz: float
    gain_db: float
    q: float


@dataclass
class ChannelEq:
    eq_on: bool
    bands: list[BandState]  # bands 1-4, in order
    lowcut_on: bool
    lowcut_hz: float


@dataclass
class Write:
    address: str
    raw: float | int
    kind: str  # "gain" or "setting": how the safety guard records it
    before_raw: float | int
    # Display text for the whole control (a band, the low cut or the EQ switch),
    # so every write belonging to it carries the same three values.
    what: str
    before: str
    after: str


def read_channel_eq(n: int, raw: Callable[[str], Optional[float]]) -> Optional[ChannelEq]:
    """The channel's EQ, or None if any of its values is not known yet."""
    if any(raw(address) is None for address in xc.eq_addresses(n)):
        return None
    base = xc.ch(n)
    bands = [
        BandState(
            type=int(raw(f"{base}/eq/{band}/type")),
            hz=eq_freq_to_hz(raw(f"{base}/eq/{band}/f")),
            gain_db=eq_gain_to_db(raw(f"{base}/eq/{band}/g")),
            q=xc.float_to_log(raw(f"{base}/eq/{band}/q"), 10.0, 0.3),
        )
        for band in xc.EQ_BANDS
    ]
    return ChannelEq(
        eq_on=bool(raw(f"{base}/eq/on")),
        bands=bands,
        lowcut_on=bool(raw(f"{base}/preamp/hpon")),
        lowcut_hz=xc.float_to_lowcut(raw(f"{base}/preamp/hpf")),
    )


def is_flat(eq: ChannelEq) -> bool:
    """Whether nobody has shaped this channel yet (EQ off counts as flat)."""
    if not eq.eq_on:
        return True
    return not eq.lowcut_on and all(_gain_is_flat(band.gain_db) for band in eq.bands)


def preset_writes(n: int, current: ChannelEq, raw_now: Callable[[str], Optional[float]],
                  inst: Instrument) -> list[Write]:
    """The changes that give channel ``n`` the starting preset of ``inst``.

    ``current`` must have been read from the same values as ``raw_now``.
    Values the console already has are left out. A Leave alone channel gets
    no writes at all.
    """
    if inst.id == LEAVE_ALONE:
        return []
    base = xc.ch(n)
    writes: list[Write] = []

    def add(address: str, value, what: str, before: str, after: str) -> None:
        address = base + address
        now = raw_now(address)
        if _same(address, now, value):
            return
        kind = "gain" if address.endswith("/g") else "setting"
        writes.append(Write(address, value, kind, now, what, before, after))

    add(*xc.encode("eq_on", True), _EQ, "On" if current.eq_on else "Off", "On")

    if inst.lowcut_hz is not None:
        before = lowcut_text(current.lowcut_hz) if current.lowcut_on else "Off"
        after = lowcut_text(inst.lowcut_hz)
        add(*xc.encode_setting("lowcut_on", True), _LOW_CUT, before, after)
        add(*xc.encode_setting("lowcut_hz", inst.lowcut_hz), _LOW_CUT, before, after)

    for preset in inst.bands:
        b = preset.band
        old = current.bands[b - 1]
        before = _current_band_text(old)
        after = _band_text(preset.gain_db, preset.hz)
        if after == before:  # only the width or type differs
            after += ", new shape"
        for address, value in (
            xc.encode_setting(f"eq{b}_type", preset.type),
            xc.encode(f"eq{b}_f", preset.hz),
            xc.encode(f"eq{b}_q", preset.q),
            xc.encode(f"eq{b}_g", preset.gain_db),
        ):
            add(address, value, f"Band {b}", before, after)

    # A starting preset replaces what was there, so flatten the other bands.
    in_preset = {preset.band for preset in inst.bands}
    for b, old in zip(xc.EQ_BANDS, current.bands):
        if b in in_preset:
            continue
        before = _current_band_text(old)
        # Gain first, so a stale gain is never heard once the type changes.
        if not _gain_is_flat(old.gain_db):
            add(*xc.encode(f"eq{b}_g", 0.0), f"Band {b}", before, "Flat")
        if old.type in _CUT_TYPES:  # a cut filter works even at 0 dB
            add(*xc.encode_setting(f"eq{b}_type", xc.EQ_TYPE_PEQ), f"Band {b}", before, "Flat")
    return writes


def describe_changes(writes: list[Write]) -> list[dict]:
    """One before/after row per control, with the low cut first."""
    rows = {w.what: {"what": w.what, "before": w.before, "after": w.after} for w in writes}
    return sorted(rows.values(), key=lambda row: row["what"] != _LOW_CUT)


def _gain_is_flat(db: float) -> bool:
    return abs(db) <= FLAT_DB + 1e-6  # allow for float rounding at the limit


def _same(address: str, now, new) -> bool:
    """Types and switches match exactly; frequency, Q and low cut within half a console step."""
    if isinstance(new, int):
        return now == new
    return abs(now - new) <= xc.setting_tolerance(address) + 1e-9


def _step_text(name: float) -> str:
    # Low steps are under 1 Hz apart, so a half must be kept or two would read the same.
    if name < 100 and name != int(name):
        return f"{name:.1f} Hz"
    return hz_text(int(round(name)))


def _hz(hz: float) -> str:
    # The console keeps frequencies in steps that are not round numbers: name
    # each step by its roundest frequency, so a value reads the same both ways.
    return _step_text(xc.round_eq_hz(hz))


def lowcut_text(hz: float) -> str:
    return _step_text(xc.round_lowcut_hz(hz))


def band_hz_text(hz: float) -> str:
    """An EQ band frequency for people: ``250 Hz``, ``5 kHz``."""
    return _hz(hz)


def _current_band_text(band: BandState) -> str:
    if band.type in _CUT_TYPES:
        return f"{xc.EQ_TYPES[band.type]} filter at {_hz(band.hz)}"
    return _band_text(band.gain_db, band.hz)


def _band_text(gain_db: float, hz: float) -> str:
    if _gain_is_flat(gain_db):
        return "Flat"
    sign = "+" if gain_db > 0 else "\u2212"
    return f"{sign}{round(abs(gain_db), 2):g} dB at {_hz(hz)}"
