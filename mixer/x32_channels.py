"""Channel strip parameters of the X32: addresses, value conversions, preamp mapping.

Every range below comes from the unofficial X32 OSC protocol document. The
console sends and accepts most parameters as floats between 0.0 and 1.0
("linf" = linear scale, "logf" = logarithmic scale between the two limits).
Enumerations (such as the compressor ratio) are plain integers.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

from mixer.x32_values import db_to_eq_gain, db_to_fader, eq_gain_to_db, fader_to_db, hz_to_eq_freq, eq_freq_to_hz

CHANNELS = range(1, 33)
EQ_BANDS = range(1, 5)  # channels have four EQ bands (buses have six)
BUSES = range(1, 17)
BUS_EQ_BANDS = range(1, 7)

COLOR_NAMES = ["off", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
EQ_TYPES = ["Low cut", "Low shelf", "Parametric", "Vintage", "High shelf", "High cut"]
RATIOS = [1.1, 1.3, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0, 20.0, 100.0]

# Headamp (preamp) gain range of the X32, in dB.
GAIN_MIN_DB, GAIN_MAX_DB = -12.0, 60.0
GAIN_STEP_DB = 0.5

# EQ band types, the values of /ch/NN/eq/N/type (same order as EQ_TYPES).
EQ_TYPE_LCUT, EQ_TYPE_LSHV, EQ_TYPE_PEQ, EQ_TYPE_VEQ, EQ_TYPE_HSHV, EQ_TYPE_HCUT = range(6)

# Frequency range of the channel low cut (/ch/NN/preamp/hpf).
LOWCUT_MIN_HZ, LOWCUT_MAX_HZ = 20.0, 400.0

# The console keeps these in fixed steps: EQ frequency 201 positions (20 Hz to
# 20 kHz), Q 72 positions, low cut 101 positions (20 to 400 Hz). A value it is
# sent is stored as the nearest step, so this app only ever sends step values.
EQ_FREQ_STEPS, EQ_Q_STEPS, LOWCUT_STEPS = 200, 71, 100


def clamp01(v: float) -> float:
    return min(max(float(v), 0.0), 1.0)


def lin_to_float(x: float, lo: float, hi: float) -> float:
    return clamp01((x - lo) / (hi - lo))


def float_to_lin(v: float, lo: float, hi: float) -> float:
    return lo + (hi - lo) * clamp01(v)


def log_to_float(x: float, lo: float, hi: float) -> float:
    return clamp01(math.log(x / lo) / math.log(hi / lo))


def float_to_log(v: float, lo: float, hi: float) -> float:
    return lo * (hi / lo) ** clamp01(v)


def to_step(v: float, steps: int) -> float:
    """The nearest of the console's ``steps + 1`` positions between 0.0 and 1.0."""
    return round(clamp01(v) * steps) / steps


_STEPS = ((re.compile(r"/eq/\d/f$"), EQ_FREQ_STEPS), (re.compile(r"/eq/\d/q$"), EQ_Q_STEPS),
          (re.compile(r"/preamp/hpf$"), LOWCUT_STEPS))


def setting_tolerance(address: str) -> float:
    """How far apart two raw values of a setting may be and still be the same setting.

    Frequency, Q and low cut: half a console step, so a board whose steps differ a
    little from the ones above still reads back what was sent. Band types and
    switches: exact (this only absorbs float rounding).
    """
    for pattern, steps in _STEPS:
        if pattern.search(address):
            return 0.5 / steps
    return 1e-4


def console_step(address: str, value):
    """What the console stores when it is sent ``value`` for ``address``."""
    if isinstance(value, float):
        for pattern, steps in _STEPS:
            if pattern.search(address):
                return to_step(value, steps)
    return value


def _round_hz(hz: float, to_float, from_float, steps: int) -> float:
    """The roundest frequency in the console step that ``hz`` falls in.

    Every value in one step reads the same, so what the app shows matches
    whatever the console reports back (a 250 Hz band reads 248.9 Hz).
    """
    position = round(clamp01(to_float(hz)) * steps)
    centre = from_float(position / steps)

    def same(c: float) -> bool:
        return c > 0 and round(clamp01(to_float(c)) * steps) == position

    exponent = math.floor(math.log10(centre))
    # Two figures, then three figures ending in 0 or 5, then any three figures.
    for unit in (10.0 ** (exponent - 1), 5 * 10.0 ** (exponent - 2), 10.0 ** (exponent - 2)):
        k = round(centre / unit)
        found = [round((k + i) * unit, 2) for i in range(-3, 4) if same((k + i) * unit)]
        if found:
            # Roundest first (1 kHz rather than 990 Hz), then the closest.
            return min(found, key=lambda c: (len(f"{c:g}".replace(".", "").strip("0")),
                                             abs(math.log(c / centre))))
    return float(f"{centre:.3g}")


def round_eq_hz(hz: float) -> float:
    """An EQ band frequency as a person would say it, e.g. 248.9 -> 250."""
    return _round_hz(hz, hz_to_eq_freq, eq_freq_to_hz, EQ_FREQ_STEPS)


def round_lowcut_hz(hz: float) -> float:
    """A low cut frequency as a person would say it, e.g. 101.0 -> 100."""
    return _round_hz(hz, lowcut_to_float, float_to_lowcut, LOWCUT_STEPS)


def ch(n: int) -> str:
    return f"/ch/{n:02d}"


def bus(n: int) -> str:
    return f"/bus/{n:02d}"


# Solo switches are numbered across the whole console: channels first, buses from 49.
_SOLO = {"channel": (CHANNELS, 0), "bus": (BUSES, 48)}


def solo_address(kind: str, n: int) -> str:
    numbers, before = _SOLO.get(kind, (range(0), 0))
    if isinstance(n, bool) or n not in numbers:
        raise ParamError("That solo switch does not exist.")
    return f"/-stat/solosw/{before + n:02d}"


def send_addresses(ch_n: int, bus_n: int) -> tuple[str, str]:
    """A channel's send to a bus: (on switch, level). The level uses the fader scale."""
    base = f"{ch(ch_n)}/mix/{bus_n:02d}"
    return f"{base}/on", f"{base}/level"


def lowcut_to_float(hz: float) -> float:
    return log_to_float(hz, LOWCUT_MIN_HZ, LOWCUT_MAX_HZ)


def float_to_lowcut(v: float) -> float:
    return float_to_log(v, LOWCUT_MIN_HZ, LOWCUT_MAX_HZ)


# ----------------------------------------------------------------------------- preamp mapping

ROUTING_ADDRESSES = [f"/config/routing/IN/{a}-{a + 7}" for a in (1, 9, 17, 25)]
CARD_ROUTING = range(16, 20)  # /config/routing/IN values for Card 1-8 ... 25-32
CHLINK_ADDRESSES = [f"/config/chlink/{a}-{a + 1}" for a in range(1, 32, 2)]


@dataclass(frozen=True)
class PreampRoute:
    index: int  # headamp number, 0 to 127
    label: str  # plain-language description of where the signal comes from

    @property
    def gain_address(self) -> str:
        return f"/headamp/{self.index:03d}/gain"


def preamp_route(source: Optional[int], routing: dict[int, int]) -> Optional[PreampRoute]:
    """Which preamp feeds a channel, or None if it cannot be worked out safely.

    ``source`` is the channel's ``config/source`` (1 to 32 means logical input
    In01 to In32). ``routing`` maps each block of eight logical inputs
    (0 for In01-08 ... 3 for In25-32) to its ``/config/routing/IN`` value:

        0-3   local XLR inputs 1-8, 9-16, 17-24, 25-32
        4-9   AES50 port A, inputs 1-8 ... 41-48
        10-15 AES50 port B, inputs 1-8 ... 41-48
        16+   card or user routing (no preamp gain is offered for these)

    Headamp numbers: 000-031 local, 032-079 AES50-A, 080-127 AES50-B.
    """
    if source is None or not 1 <= source <= 32:
        return None
    block, position = divmod(source - 1, 8)
    value = routing.get(block)
    if value is None:
        return None
    if 0 <= value <= 3:
        number = value * 8 + position
        return PreampRoute(number, f"local input {number + 1}")
    if 4 <= value <= 9:
        number = (value - 4) * 8 + position
        return PreampRoute(32 + number, f"AES50 port A input {number + 1}")
    if 10 <= value <= 15:
        number = (value - 10) * 8 + position
        return PreampRoute(80 + number, f"AES50 port B input {number + 1}")
    return None


def is_playback(source: Optional[int], routing: dict[int, int]) -> bool:
    """Whether a channel plays back from the computer card (``source`` and ``routing``
    as for :func:`preamp_route`). Unknown routing counts as not playback."""
    if source is None or not 1 <= source <= 32:
        return False
    return routing.get((source - 1) // 8) in CARD_ROUTING


def eq_addresses(n: int) -> list[str]:
    """Every address read for a channel's EQ and low cut."""
    base = ch(n)
    bands = [f"{base}/eq/{band}/{x}" for band in EQ_BANDS for x in ("type", "f", "g", "q")]
    return [f"{base}/eq/on", *bands, f"{base}/preamp/hpon", f"{base}/preamp/hpf"]


# ----------------------------------------------------------------------------- controls

_EQ_PARAM = re.compile(r"^eq([1-9])_(f|g|q)$")
_EQ_TYPE_PARAM = re.compile(r"^eq([1-4])_type$")


class ParamError(ValueError):
    """The page asked for something that is not a valid change."""


def _number(value) -> float:
    if isinstance(value, bool):
        raise ParamError("That is not a number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ParamError("That is not a number.") from None
    if math.isnan(number) or math.isinf(number):
        raise ParamError("That is not a number.")
    return number


def _in_range(value, lo: float, hi: float, name: str) -> float:
    number = _number(value)
    if not lo <= number <= hi:
        raise ParamError(f"{name} must be between {lo:g} and {hi:g}.")
    return number


def encode(param: str, value, fader_ceiling_db: float = 5.0, bands: int = 4) -> tuple[str, object]:
    """A control name and friendly value to (address below /ch/NN or a bus, OSC value)."""
    if param == "fader":
        db = min(max(_number(value), -90.0), fader_ceiling_db)
        return "/mix/fader", float(db_to_fader(db))
    if param == "mute":
        return "/mix/on", 0 if bool(value) else 1
    if param == "pan":
        return "/mix/pan", float(lin_to_float(_in_range(value, -100, 100, "Pan"), -100.0, 100.0))
    if param == "eq_on":
        return "/eq/on", 1 if bool(value) else 0
    match = _EQ_PARAM.match(param)
    if match and int(match.group(1)) <= bands:
        band, kind = match.group(1), match.group(2)
        if kind == "f":
            hz = _in_range(value, 20, 20000, "Frequency")
            return f"/eq/{band}/f", to_step(hz_to_eq_freq(hz), EQ_FREQ_STEPS)
        if kind == "g":
            return f"/eq/{band}/g", float(db_to_eq_gain(_in_range(value, -15, 15, "Gain")))
        q = _in_range(value, 0.3, 10, "Q")  # the console's Q scale runs from 10 (value 0) down to 0.3
        return f"/eq/{band}/q", to_step(log_to_float(q, 10.0, 0.3), EQ_Q_STEPS)
    if param == "dyn_on":
        return "/dyn/on", 1 if bool(value) else 0
    if param == "dyn_thr":
        return "/dyn/thr", float(lin_to_float(_in_range(value, -60, 0, "Threshold"), -60.0, 0.0))
    if param == "dyn_ratio":
        index = int(_in_range(value, 0, len(RATIOS) - 1, "Ratio"))
        return "/dyn/ratio", index
    if param == "dyn_knee":
        return "/dyn/knee", float(lin_to_float(_in_range(value, 0, 5, "Knee"), 0.0, 5.0))
    if param == "dyn_mgain":
        return "/dyn/mgain", float(lin_to_float(_in_range(value, 0, 24, "Makeup gain"), 0.0, 24.0))
    if param == "dyn_attack":
        return "/dyn/attack", float(lin_to_float(_in_range(value, 0, 120, "Attack"), 0.0, 120.0))
    if param == "dyn_release":
        return "/dyn/release", float(log_to_float(_in_range(value, 5, 4000, "Release"), 5.0, 4000.0))
    raise ParamError("That control does not exist.")


def encode_setting(param: str, value) -> tuple[str, object]:
    """Like :func:`encode`, for the band type and low cut settings.

    These are not Mixer page controls, so :func:`is_valid_param` rejects them.
    """
    match = _EQ_TYPE_PARAM.match(param)
    if match:
        kind = _in_range(value, EQ_TYPE_LCUT, EQ_TYPE_HCUT, "EQ type")
        if not kind.is_integer():
            raise ParamError("EQ type must be a whole number.")
        return f"/eq/{match.group(1)}/type", int(kind)
    if param == "lowcut_on":
        return "/preamp/hpon", 1 if bool(value) else 0
    if param == "lowcut_hz":
        hz = _in_range(value, LOWCUT_MIN_HZ, LOWCUT_MAX_HZ, "Low cut")
        return "/preamp/hpf", to_step(lowcut_to_float(hz), LOWCUT_STEPS)
    raise ParamError("That control does not exist.")


FADER_PARAMS = {"fader", "mute"}
CHANNEL_ONLY_PARAMS = {"pan", "eq_on", "dyn_on", "dyn_thr", "dyn_ratio", "dyn_knee",
                       "dyn_mgain", "dyn_attack", "dyn_release"}


def is_valid_param(param: str, bands: int = 4) -> bool:
    match = _EQ_PARAM.match(param)
    return (param in FADER_PARAMS or param in CHANNEL_ONLY_PARAMS
            or bool(match) and int(match.group(1)) <= bands)


# ----------------------------------------------------------------------------- reading

def decode_fader(raw) -> Optional[float]:
    return None if raw is None else round(fader_to_db(raw), 1)


def decode_eq_band(get, base: str, band: int) -> dict:
    """Read one EQ band using ``get(address) -> raw or None``."""
    f, g, q, kind = (get(f"{base}/eq/{band}/{x}") for x in ("f", "g", "q", "type"))
    return {
        "band": band,
        "type": None if kind is None else int(kind),
        "type_name": None if kind is None or not 0 <= int(kind) < len(EQ_TYPES) else EQ_TYPES[int(kind)],
        "f": None if f is None else round(eq_freq_to_hz(f), 1),
        "g": None if g is None else round(eq_gain_to_db(g), 2),
        "q": None if q is None else round(float_to_log(q, 10.0, 0.3), 2),
    }


def decode_dynamics(get, base: str) -> dict:
    def number(name, fn):
        raw = get(f"{base}/dyn/{name}")
        return None if raw is None else fn(raw)

    ratio = get(f"{base}/dyn/ratio")
    return {
        "on": None if get(f"{base}/dyn/on") is None else bool(get(f"{base}/dyn/on")),
        "thr": number("thr", lambda v: round(float_to_lin(v, -60.0, 0.0), 1)),
        "ratio_index": None if ratio is None else int(ratio),
        "ratio": None if ratio is None or not 0 <= int(ratio) < len(RATIOS) else RATIOS[int(ratio)],
        "knee": number("knee", lambda v: round(float_to_lin(v, 0.0, 5.0), 1)),
        "mgain": number("mgain", lambda v: round(float_to_lin(v, 0.0, 24.0), 1)),
        "attack": number("attack", lambda v: round(float_to_lin(v, 0.0, 120.0))),
        "release": number("release", lambda v: round(float_to_log(v, 5.0, 4000.0))),
    }
