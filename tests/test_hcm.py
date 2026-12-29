import numpy as np
import pytest

from old_milton import hcm, replication


def test_worked_example_from_gdot_report():
    """North Point eastbound through, 2027 no-build AM (PDF p. 142): d1 = 6.1 s, d2 = 4.4 s."""
    x = 1255 / 1569
    assert hcm.uniform_delay(x, 71.2, 160, platoon_ratio=2.0) == pytest.approx(6.1, abs=0.1)
    assert hcm.incremental_delay(x, 1569) == pytest.approx(4.4, abs=0.1)


def test_replicates_published_delays():
    r = replication.replicate()
    r = r[r.included]
    error = r.error.abs()
    assert len(r) > 300
    assert error.median() < 0.1
    assert error.mean() < 1.0
    assert r.computed.corr(r.published) > 0.998


def test_three_design_year_reports_overfill_their_cycle():
    timing = replication.signal_timing()
    bad = timing[timing.overfull]
    assert set(bad.index) == {("2047_no_build", "AM", "north_point"), ("2047_build", "AM", "north_point"),
                              ("2047_build", "AM", "kimball_bridge")}
    assert bad.ring_sum.between(215, 230).all()


def test_delay_behaves():
    greens = np.arange(20.0, 100.0, 5)
    delay = hcm.control_delay(800, 3500, greens, 120)
    assert (np.diff(delay) < 0).all()  # more green, less delay
    assert hcm.uniform_delay(0.5, 60, 120, platoon_ratio=2.0) == pytest.approx(0)  # all arrive on green
    assert hcm.uniform_delay(0.5, 60, 120, 1.0) == pytest.approx(0.5 * 120 * 0.25 / 0.75)


def test_level_of_service_grades():
    assert [hcm.level_of_service(d) for d in (5, 15, 30, 50, 70, 90)] == list("ABCDEF")
