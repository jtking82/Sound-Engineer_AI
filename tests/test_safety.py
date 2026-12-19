import pytest

from ai.safety import Limits, Origin, SafetyGuard

ADDR = "/main/st/eq/2/g"


def make(**kw):
    return SafetyGuard(Limits(**kw))


def test_auto_step_is_capped():
    g = make()
    p = g.plan(ADDR, "eq", 0.0, -3.0, Origin.AUTO, now=100)
    assert p.allowed and p.applied_db == pytest.approx(-1.0)


def test_approved_step_is_larger_but_capped():
    g = make()
    p = g.plan(ADDR, "eq", 0.0, -5.0, Origin.APPROVED, now=100)
    assert p.allowed and p.applied_db == pytest.approx(-3.0)


def test_total_cut_limit_from_baseline():
    g = make(eq_max_cut_db=3.0, min_interval_s=0)
    now, cur = 0.0, 0.0
    for _ in range(10):
        p = g.plan(ADDR, "eq", cur, -1.0, Origin.AUTO, now)
        if not p.allowed:
            break
        g.commit(ADDR, cur, 0.5 + cur / 30, p.new_db, now)
        cur = p.new_db
        now += 1
    assert cur == pytest.approx(-3.0)
    assert "Limit reached" in p.reason


def test_auto_never_boosts_by_default():
    g = make()
    p = g.plan(ADDR, "eq", 0.0, +1.0, Origin.AUTO, now=0)
    assert not p.allowed and "boost" in p.reason.lower()
    # ...but a person can approve a boost
    assert g.plan(ADDR, "eq", 0.0, +1.0, Origin.APPROVED, now=0).allowed


def test_boost_limit_applies_to_people_too():
    g = make(eq_max_boost_db=2.0)
    g.commit(ADDR, 0.0, 0.5, 0.0, now=0)
    p = g.plan(ADDR, "eq", 2.0, +1.0, Origin.APPROVED, now=100)
    assert not p.allowed


def test_cooldown_only_for_auto():
    g = make(min_interval_s=8)
    g.commit(ADDR, 0.0, 0.5, -1.0, now=100)
    assert not g.plan(ADDR, "eq", -1.0, -1.0, Origin.AUTO, now=104).allowed
    assert g.plan(ADDR, "eq", -1.0, -1.0, Origin.AUTO, now=109).allowed
    assert g.plan(ADDR, "eq", -1.0, -1.0, Origin.APPROVED, now=101).allowed


def test_hands_off_blocks_everything():
    g = make()
    g.hands_off = True
    for origin in Origin:
        assert not g.plan(ADDR, "eq", 0.0, -1.0, origin, now=0).allowed


def test_human_moves_win():
    g = make(external_hold_s=60)
    g.note_external(ADDR, 0.0, 0.5, now=0)  # first sighting is just a reading
    g.commit(ADDR, 0.0, 0.5, -1.0, now=0)
    # echo of our own write is ignored
    assert not g.note_external(ADDR, -1.1, 0.46, now=1)
    # a person drags it
    assert g.note_external(ADDR, -4.0, 0.37, now=10)
    assert not g.plan(ADDR, "eq", -4.0, -1.0, Origin.AUTO, now=30).allowed
    assert g.plan(ADDR, "eq", -4.0, -1.0, Origin.AUTO, now=71).allowed
    # their position is the new starting point, so limits are measured from it
    assert g.baseline(ADDR) == pytest.approx(-4.0)


def test_a_person_touching_one_control_pauses_the_whole_mix():
    g = make(external_hold_s=60)
    other_band = "/main/st/eq/3/g"
    fader = "/main/st/mix/fader"
    for a in (ADDR, other_band, fader, "/mtx/01/mix/fader"):
        g.note_external(a, 0.0, 0.5, now=0)
    assert g.note_external(ADDR, -3.0, 0.4, now=5)  # even though the app never touched it
    for address, kind in ((other_band, "eq"), (fader, "fader")):
        p = g.plan(address, kind, 0.0, -1.0, Origin.AUTO, now=10)
        assert not p.allowed and "by hand" in p.reason
    # people are never blocked by the pause, and other mixes are unaffected
    assert g.plan(other_band, "eq", 0.0, -1.0, Origin.APPROVED, now=10).allowed
    assert g.plan("/mtx/01/mix/fader", "fader", 0.0, -1.0, Origin.AUTO, now=10).allowed


def test_first_reading_and_unchanged_readings_are_not_people():
    g = make()
    assert not g.note_external(ADDR, 0.0, 0.5, now=0)  # first sighting
    assert not g.note_external(ADDR, 0.1, 0.5, now=5)  # console rounding noise
    assert g.plan(ADDR, "eq", 0.0, -1.0, Origin.AUTO, now=10).allowed


def test_scope_of():
    from ai.safety import scope_of

    assert scope_of("/main/st/eq/2/g") == "main/st"
    assert scope_of("/mtx/02/mix/fader") == "mtx/02"


def test_never_forced_back_into_range():
    g = make(eq_abs_max_db=4.0)
    # someone set +8 dB by hand; a cut must still be allowed, a further boost not
    assert g.plan(ADDR, "eq", 8.0, -1.0, Origin.APPROVED, now=0).allowed
    assert not g.plan(ADDR, "eq", 8.0, +1.0, Origin.APPROVED, now=0).allowed


def test_fader_ceiling():
    g = make(fader_abs_max_db=5.0, fader_max_up_db=20.0)
    assert not g.plan("/main/st/mix/fader", "fader", 5.0, +1.0, Origin.MANUAL, now=0).allowed
    p = g.plan("/main/st/mix/fader", "fader", 4.5, +3.0, Origin.MANUAL, now=0)
    assert p.allowed and p.new_db == pytest.approx(5.0)


def test_eq_values_are_quantised_to_console_steps():
    g = make()
    p = g.plan(ADDR, "eq", 0.0, -0.9, Origin.APPROVED, now=0)
    assert p.new_db == pytest.approx(-1.0)  # nearest 0.25 dB step


def test_revert_returns_original_raw_values_once():
    g = make()
    g.commit(ADDR, 0.0, 0.5, -1.0, now=0)
    g.commit(ADDR, -1.0, 0.4667, -2.0, now=10)  # second change must keep the first original
    assert g.take_reverts() == [(ADDR, 0.5)]
    assert g.take_reverts() == []
    assert g.baseline(ADDR) is None
