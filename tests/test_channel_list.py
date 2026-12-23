"""The confirmed channel list. No console, and only ever writes under tmp_path."""

import json

import pytest

from ai.instruments import LEAVE_ALONE, load_instruments
from app.channel_list import ChannelList, channels_path


def make(tmp_path):
    return ChannelList(tmp_path / "channels.json", load_instruments())


def test_path_sits_beside_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("CSAI_CONFIG_DIR", str(tmp_path))
    assert channels_path() == tmp_path / "channels.json"


def test_guesses_and_needs_setup(tmp_path):
    cl = make(tmp_path)
    cl.update({5: "Acoustic", 7: "Keys L", 8: "Keys R", 18: "Playback L"}, linked={7}, playback={18})
    assert [e.n for e in cl.entries()] == [5, 7, 18]
    assert cl.entry_for(8).n == 7 and cl.members(7) == [7, 8]
    assert cl.entry_for(7).partner == 8 and cl.entry_for(7).name == "Keys L"
    assert cl.needs_setup and cl.helped_kind(5) == LEAVE_ALONE      # not confirmed yet


def test_unchanged_update_reports_no_change(tmp_path):
    cl = make(tmp_path)
    assert cl.update({5: "Acoustic"}, set(), set())
    assert not cl.update({5: "Acoustic"}, set(), set())
    assert cl.entry_for(99) is None and cl.helped_kind(99) == LEAVE_ALONE


def test_confirm_saves_and_reloads(tmp_path):
    cl = make(tmp_path)
    cl.update({5: "Acoustic"}, set(), set())
    assert cl.confirm({5: "acoustic_guitar"}) == (True, "")
    again = make(tmp_path)
    again.update({5: "Acoustic"}, set(), set())
    assert again.helped_kind(5) == "acoustic_guitar" and not again.needs_setup
    assert json.loads((tmp_path / "channels.json").read_text()) == {
        "version": 1, "channels": {"5": {"name": "Acoustic", "kind": "acoustic_guitar"}}}
    assert not (tmp_path / "channels.tmp").exists()


def test_confirm_marks_every_entry(tmp_path):
    cl = make(tmp_path)
    cl.update({5: "Acoustic", 6: "", 7: "Keys L", 8: "Keys R"}, linked={7}, playback=set())
    assert cl.confirm({8: "acoustic_guitar"}) == (True, "")     # either channel of a pair
    assert cl.helped_kind(7) == cl.helped_kind(8) == "acoustic_guitar"
    assert all(e.confirmed for e in cl.entries()) and not cl.needs_setup
    again = make(tmp_path)
    again.update({5: "Acoustic", 6: "", 7: "Keys L", 8: "Keys R"}, linked={7}, playback=set())
    assert all(e.confirmed for e in again.entries())


def test_unnamed_channels_do_not_need_setup(tmp_path):
    cl = make(tmp_path)
    cl.update({6: ""}, set(), set())
    assert cl.entry_for(6).kind == LEAVE_ALONE and not cl.needs_setup


@pytest.mark.parametrize("bad", [{5: "kazoo"}, {40: "lead_vocal"}])
def test_refused_confirm_changes_nothing(tmp_path, bad):
    cl = make(tmp_path)
    cl.update({5: "Acoustic", 6: "Vocal"}, set(), set())
    ok, msg = cl.confirm({6: "lead_vocal", **bad})
    assert not ok and msg
    assert cl.needs_setup and not any(e.confirmed for e in cl.entries())
    assert not (tmp_path / "channels.json").exists()


def test_rename_drops_back_to_a_guess(tmp_path):   # Review Focus 3
    cl = make(tmp_path)
    cl.update({3: "Vocal 2"}, set(), set())
    cl.confirm({3: "backing_vocal"})
    assert not cl.update({3: "Vocal 2"}, set(), set())
    assert cl.helped_kind(3) == "backing_vocal"
    assert cl.update({3: "Guest"}, set(), set())
    e = cl.entry_for(3)
    assert not e.confirmed and e.kind == LEAVE_ALONE and cl.helped_kind(3) == LEAVE_ALONE


def test_playback_is_locked(tmp_path):
    cl = make(tmp_path)
    cl.update({18: "Lead Vox"}, set(), playback={18})
    e = cl.entry_for(18)
    assert e.kind == LEAVE_ALONE and e.playback and e.confirmed
    assert e.guessed == "lead_vocal" and not cl.needs_setup
    ok, msg = cl.confirm({18: "lead_vocal"})
    assert not ok and "playback" in msg.lower()


def test_playback_on_either_side_locks_the_pair(tmp_path):
    cl = make(tmp_path)
    cl.update({17: "Keys L", 18: "Keys R"}, linked={17}, playback={18})
    assert cl.entry_for(17).playback and cl.helped_kind(17) == LEAVE_ALONE


def test_playback_does_not_erase_a_saved_kind(tmp_path):
    cl = make(tmp_path)
    cl.update({5: "Acoustic"}, set(), set())
    cl.confirm({5: "acoustic_guitar"})
    cl.update({5: "Acoustic"}, set(), playback={5})     # soundcheck
    assert cl.confirm({}) == (True, "")
    cl.update({5: "Acoustic"}, set(), set())
    assert cl.helped_kind(5) == "acoustic_guitar"


def pair(tmp_path, names, linked=(7,)):
    cl = make(tmp_path)
    cl.update(names, linked=set(linked), playback=set())
    return cl


def assert_pair_unconfirmed(cl):
    assert not cl.entry_for(7).confirmed and cl.needs_setup
    assert cl.helped_kind(7) == cl.helped_kind(8) == LEAVE_ALONE


def test_linking_after_confirmation_needs_a_new_one(tmp_path):
    cl = pair(tmp_path, {7: "Acoustic", 8: "Pastor"}, linked=())
    cl.confirm({7: "acoustic_guitar"})
    assert cl.update({7: "Acoustic", 8: "Pastor"}, linked={7}, playback=set())
    assert_pair_unconfirmed(cl)


def test_renaming_the_even_half_drops_the_pair(tmp_path):
    cl = pair(tmp_path, {7: "Keys L", 8: "Keys R"})
    cl.confirm({7: "acoustic_guitar"})
    assert cl.update({7: "Keys L", 8: "Pastor"}, linked={7}, playback=set())
    assert_pair_unconfirmed(cl)


def test_confirmed_pair_reloads(tmp_path):
    pair(tmp_path, {7: "Keys L", 8: "Keys R"}).confirm({7: "acoustic_guitar"})
    assert json.loads((tmp_path / "channels.json").read_text())["channels"]["7"] == {
        "name": "Keys L", "partner_name": "Keys R", "kind": "acoustic_guitar"}
    again = pair(tmp_path, {7: "Keys L", 8: "Keys R"})
    assert again.helped_kind(7) == again.helped_kind(8) == "acoustic_guitar"
    assert not again.needs_setup


def test_pair_record_does_not_confirm_a_single_channel(tmp_path):
    pair(tmp_path, {7: "Keys L", 8: "Keys R"}).confirm({7: "acoustic_guitar"})
    cl = pair(tmp_path, {7: "Keys L", 8: "Keys R"}, linked=())
    assert not cl.entry_for(7).confirmed and cl.helped_kind(7) == LEAVE_ALONE


@pytest.mark.parametrize("content", [
    "{nope", "[]", '{"version": 1, "channels": []}',
    '{"version": 1, "channels": {"5": "x"}}',
    '{"version": 1, "channels": {"5": {"name": "Acoustic", "kind": "kazoo"}}}',
    '{"version": 1, "channels": {"5": {"name": "Acoustic", "kind": []}}}',
])
def test_corrupt_file_is_ignored(tmp_path, content):
    (tmp_path / "channels.json").write_text(content)
    cl = make(tmp_path)
    cl.update({5: "Acoustic"}, set(), set())
    assert cl.needs_setup


def test_failed_save_is_reported(tmp_path):
    (tmp_path / "file").write_text("")
    cl = ChannelList(tmp_path / "file" / "channels.json", load_instruments())
    cl.update({5: "Acoustic"}, set(), set())
    ok, msg = cl.confirm({5: "acoustic_guitar"})
    assert not ok and msg and cl.needs_setup
