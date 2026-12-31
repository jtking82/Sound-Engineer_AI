"""Settings: the defaults, the move on from the old ones, and bad values."""

import json

import pytest

from app.engine import Engine
from app.settings import Settings, load, save
from audio.sources import SyntheticSource


def test_new_defaults():
    s = Settings()
    assert (s.averaging_seconds, s.tolerance_db, s.persist_seconds) == (30.0, 6.0, 20.0)
    assert (s.target_db, s.settings_version) == (None, 2)


def test_old_saved_defaults_are_moved_on():          # Review Focus 1
    s = Settings.from_dict({"tolerance_db": 5.0, "persist_seconds": 10.0}).validate()
    assert (s.tolerance_db, s.persist_seconds, s.settings_version) == (6.0, 20.0, 2)


def test_values_a_person_chose_are_kept():
    s = Settings.from_dict({"tolerance_db": 4.0, "persist_seconds": 15.0}).validate()
    assert (s.tolerance_db, s.persist_seconds) == (4.0, 15.0)


def test_a_version_below_2_is_moved_on():
    s = Settings.from_dict({"settings_version": 1, "tolerance_db": 5.0, "persist_seconds": 10.0})
    assert (s.tolerance_db, s.persist_seconds, s.settings_version) == (6.0, 20.0, 2)


def test_old_values_chosen_after_the_move_are_kept():
    s = Settings.from_dict({"settings_version": 2, "tolerance_db": 5.0, "persist_seconds": 10.0})
    assert (s.tolerance_db, s.persist_seconds) == (5.0, 10.0)


def test_saved_old_file_is_moved_on_once(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"tolerance_db": 5.0, "persist_seconds": 10.0}))
    s = load(path)
    assert (s.tolerance_db, s.persist_seconds) == (6.0, 20.0)
    s.tolerance_db = 5.0  # someone chooses the old value again
    save(s, path)
    assert load(path).tolerance_db == 5.0


@pytest.mark.parametrize("bad", [[1] * 7, ["a"] * 8, [20] * 8, "flat", [True] * 8,
                                 [float("nan")] * 8])
def test_bad_target_falls_back(bad):                  # Review Focus 2
    assert Settings.from_dict({"target_db": bad}).validate().target_db is None


def test_good_target_is_kept():
    wanted = [15, -15, 0, 0, 0, 0, 0, 1.5]
    assert Settings.from_dict({"target_db": wanted}).target_db == wanted


@pytest.mark.parametrize("value, expected", [
    (5, 5), (120, 120), (4.9, 30.0), (121, 30.0), ("30", 30.0), (None, 30.0)])
def test_averaging_seconds_range(value, expected):
    assert Settings.from_dict({"averaging_seconds": value}).averaging_seconds == expected


def test_settings_reach_the_advisor():
    target = [1.0] * 8
    engine = Engine(Settings(averaging_seconds=40.0, target_db=target),
                    SyntheticSource("balanced"), simulated=True)
    advisor = engine.advisor
    assert (advisor.slow_s, advisor.target_db) == (20.0, target)
    assert (advisor.tolerance_db, advisor.persist_s) == (6.0, 20.0)
