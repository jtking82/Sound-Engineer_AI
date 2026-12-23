import json
from pathlib import Path

import pytest

import ai.instruments
from ai.instruments import LEAVE_ALONE, guess_instrument, load_instruments
from audio.bands import BAND_CENTERS

SHIPPED = Path(ai.instruments.__file__).with_name("instruments.json")

NAMES = [
    ("Pastor", "speaking"), ("Worship Ldr", "lead_vocal"), ("Vocal 2", "backing_vocal"),
    ("Acoustic", "acoustic_guitar"), ("AG", "acoustic_guitar"), ("Elec Gtr", "electric_guitar"),
    ("Bass DI", "bass"), ("Keys L", "keys"), ("Kick", "kick"), ("Snare", "snare"),
    ("Tom 1", "toms"), ("OH L", "overheads"), ("Lav 1", "speaking"),
    ("Hi-hat", "leave_alone"), ("Playback L", "leave_alone"), ("Click", "leave_alone"),
    ("Vox Trk", "leave_alone"), ("", "leave_alone"), ("Guest", "leave_alone"),
    ("Lead Gtr", "electric_guitar"), ("Lead Gtr Vox", "electric_guitar"),
    ("Lead Guitar", "electric_guitar"), ("Ld Gtr", "electric_guitar"),
    ("Bass Drum", "kick"), ("Bass Voc", "backing_vocal"), ("Bass Vox", "backing_vocal"),
    ("Bass Vocal", "backing_vocal"), ("Bass Drum Trk", "leave_alone"),
]


@pytest.mark.parametrize("name,kind", NAMES)
def test_guess_from_name(name, kind):
    assert guess_instrument(name, load_instruments()) == kind


@pytest.mark.parametrize("name,kind", [
    ("Lead Vox", "lead_vocal"), ("Bass Gtr", "bass"), ("BASS", "bass"),
    ("Drum Bass", "bass"),         # a phrase's words must be in order
    ("Lead Vox Gtr", "lead_vocal"),  # and next to each other
    ("Agnes", "leave_alone"),  # short keywords never match the start of a word
    ("Keyboard", "keys"),      # keywords of 4+ letters do
])
def test_guess_matching_rules(name, kind):
    assert guess_instrument(name, load_instruments()) == kind


def test_shipped_presets_obey_the_rules():
    inst = load_instruments()
    assert LEAVE_ALONE in inst and inst["acoustic_guitar"].label == "Acoustic guitar"
    for i in inst.values():
        assert len(i.bands) <= 3
        assert all(-4 <= b.gain_db <= 2 for b in i.bands)


def test_shipped_instruments_and_targets():
    inst = load_instruments()
    assert list(inst) == [
        "lead_vocal", "backing_vocal", "speaking", "acoustic_guitar", "electric_guitar",
        "bass", "keys", "kick", "snare", "toms", "overheads", LEAVE_ALONE]
    for i in inst.values():
        if i.id != LEAVE_ALONE:
            assert list(i.target_db) == [
                c for c in BAND_CENTERS if i.judge_from_hz <= c <= i.judge_to_hz]
    leave = inst[LEAVE_ALONE]
    assert leave.label == "Leave alone"
    assert (leave.lowcut_hz, leave.bands, leave.target_db) == (None, (), {})
    acoustic = inst["acoustic_guitar"]
    assert acoustic.lowcut_hz == 100
    assert [(b.hz, b.gain_db) for b in acoustic.bands] == [(250, -2), (5000, 1.5)]
    assert all(type(b.type) is int for i in inst.values() for b in i.bands)


def _set(key, value):
    return lambda inst: inst.__setitem__(key, value)


def _band(key, value):
    return lambda inst: inst["bands"][0].__setitem__(key, value)


@pytest.mark.parametrize("breaks", [
    _band("gain_db", 3), _band("gain_db", -4.5), _band("band", 0), _band("band", 5),
    _band("band", 3),  # same number as the other band
    _band("q", 0.2), _band("q", 11), _band("type", 6), _band("hz", "low"),
    _set("lowcut_hz", 10), _set("lowcut_hz", 500), _set("judge_from_hz", 8000),
    _set("target_db", {"125": 0}),
    lambda inst: inst["bands"].extend(
        [dict(inst["bands"][0], band=1), dict(inst["bands"][0], band=4)]),
    lambda inst: inst.pop("keywords"),
])
def test_bad_preset_is_refused(tmp_path, breaks):
    data = json.loads(SHIPPED.read_text(encoding="utf-8"))
    breaks(next(i for i in data["instruments"] if i["id"] == "acoustic_guitar"))
    path = tmp_path / "instruments.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Acoustic guitar"):
        load_instruments(path)
