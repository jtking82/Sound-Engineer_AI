import pytest

from mixer import scales


@pytest.mark.parametrize("value,db", [(1.0, 10.0), (0.75, 0.0), (0.5, -10.0),
                                      (0.25, -30.0), (0.0625, -60.0), (0.0, -90.0)])
def test_fader_curve_known_points(value, db):
    assert scales.fader_to_db(value) == pytest.approx(db)


@pytest.mark.parametrize("db", [-80, -45, -20.5, -10, -3, 0, 4.5, 10])
def test_fader_round_trip_within_one_step(db):
    assert scales.fader_to_db(scales.db_to_fader(db)) == pytest.approx(db, abs=0.2)


def test_fader_is_quantised_to_1024_steps():
    value = scales.db_to_fader(-7.3)
    assert value * 1023 == pytest.approx(round(value * 1023))


def test_eq_gain():
    assert scales.eq_gain_to_db(0.5) == 0.0
    assert scales.db_to_eq_gain(-15) == 0.0
    assert scales.db_to_eq_gain(15) == 1.0
    assert scales.eq_gain_to_db(scales.db_to_eq_gain(-1.6)) == pytest.approx(-1.5)  # 0.25 dB steps


@pytest.mark.parametrize("hz", [20, 100, 250, 1000, 3150, 20000])
def test_eq_frequency_round_trip(hz):
    assert scales.eq_freq_to_hz(scales.hz_to_eq_freq(hz)) == pytest.approx(hz, rel=0.02)


def test_eq_q_range():
    assert scales.eq_q_to_value(0.0) == pytest.approx(10.0)
    assert scales.eq_q_to_value(1.0) == pytest.approx(0.3)
    assert scales.eq_q_to_value(scales.q_to_eq_q(2.0)) == pytest.approx(2.0, rel=0.03)
