import pytest

from old_milton import data, timing
from old_milton.coordination import optimize_offsets, through_delay
from old_milton.demand import Volumes, generate


@pytest.mark.parametrize("signal", data.SIGNALS)
@pytest.mark.parametrize("design", ["four_lane", "six_lane"])
@pytest.mark.parametrize("cycle", [100, 160])
def test_searched_plans_fill_the_cycle_and_respect_minimums(signal, design, cycle):
    volumes = Volumes.from_diagrams("2027_no_build", "AM")
    plan = timing.best_splits(signal, design, volumes.table.loc[signal], cycle)
    d = plan.duration
    side = d[4] + d[8] if signal in timing.SPLIT_PHASED else d[3] + d[4]
    assert min(d.values()) >= 0
    assert d[1] + d[2] + side == pytest.approx(cycle)
    assert d[5] + d[6] + side == pytest.approx(cycle)
    assert 2 in plan.windows() and 6 in plan.windows()
    for phase, (start, end) in plan.windows().items():
        assert end - start >= timing.MIN_GREEN[phase] - 1e-9


def test_conflicting_phases_never_overlap():
    volumes = Volumes.from_diagrams("2047_no_build", "PM")
    conflicts = [(1, 2), (5, 6), (3, 4), (7, 8), (2, 4), (2, 8), (6, 4), (6, 8)]
    for signal in data.SIGNALS:
        w = timing.best_splits(signal, "four_lane", volumes.table.loc[signal], 180).windows()
        for a, b in conflicts:
            if a in w and b in w:
                assert w[a][1] <= w[b][0] or w[b][1] <= w[a][0], (signal, a, b)


def test_search_agrees_with_gdot_at_the_busiest_signal():
    volumes = Volumes.from_diagrams("2027_no_build", "AM").table.loc["north_point"]
    ours = timing.best_splits("north_point", "four_lane", volumes, 160).duration
    gdot = timing.gdot_plan("2027_no_build", "AM", "north_point").duration
    assert max(abs(ours[p] - gdot[p]) for p in range(1, 9)) <= 5


def test_offsets_improve_on_no_coordination():
    import numpy as np

    volumes = Volumes.from_diagrams("2027_no_build", "AM")
    plans = {s: timing.gdot_plan("2027_no_build", "AM", s) for s in data.SIGNALS}
    zero = through_delay(plans, volumes, "four_lane", np.zeros((1, 7)))[0]
    tuned, delay = optimize_offsets(plans, volumes, "four_lane", starts=3)
    assert delay < 0.9 * zero
    assert tuned["north_point"].offset == 0


def test_trips_reproduce_published_turning_volumes():
    volumes = Volumes.from_diagrams("2027_no_build", "AM")
    counts = {}
    seeds = range(4)
    for seed in seeds:
        trips = generate(volumes, seed)
        for turns in trips[trips.measured].turns:
            for j, approach, turn in turns:
                counts[j, approach + turn] = counts.get((j, approach + turn), 0) + 1 / len(seeds)
    for j in range(7):
        for movement in data.MOVEMENTS:
            target = volumes.table.iloc[j][movement]
            got = counts.get((j, movement), 0)
            geh = ((got - target) ** 2 * 2 / max(got + target, 1)) ** 0.5
            assert geh < 3, (j, movement, target, got)
