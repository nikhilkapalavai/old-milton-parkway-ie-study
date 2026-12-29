"""The published numbers must follow from the stored simulation results."""

import json

import numpy as np
import pandas as pd
import pytest

from old_milton import analysis, data, economics

SUMMARY = json.loads((data.RESULTS / "summary.json").read_text())
MAIN = pd.read_csv(data.RESULTS / "simulation" / "main.csv")


def case(year, period):
    return next(r for r in SUMMARY["main"] if r["year"] == year and r["period"] == period)


def test_summary_is_up_to_date():
    fresh = json.loads(json.dumps(analysis.main_results(MAIN)))
    assert fresh == SUMMARY["main"]


def test_every_vehicle_finished_and_designs_faced_the_same_trips():
    assert (MAIN.missing == 0).all() and (MAIN.unfinished == 0).all()
    trips = MAIN.groupby(["condition", "period", "seed"]).vehicles.nunique()
    assert (trips == 1).all()


def test_tuning_and_evaluation_seeds_do_not_overlap():
    tuning = pd.read_csv(data.RESULTS / "simulation" / "cycles.csv")
    assert not set(tuning.seed) & set(MAIN.seed)


def test_six_lanes_beat_four_for_every_seed_in_the_morning():
    runs = MAIN[(MAIN.condition == "2027_no_build") & (MAIN.period == "AM")]
    wide = runs.pivot(index="seed", columns="design", values="delay_per_vehicle")
    assert (wide.four_lane > wide.six_lane).all()


@pytest.mark.parametrize("period", ["AM", "PM"])
def test_readme_quotes_the_current_results(period):
    text = (data.ROOT / "README.md").read_text(encoding="utf-8")
    row = case(2027, period)
    for design in ("four_lane", "spot_widening", "six_lane_same_demand", "six_lane_build_demand"):
        assert f"{row[design]['delay_per_vehicle']['mean']:.0f}" in text


def test_present_value_matches_the_annuity_formula():
    rate, years = 0.07, 20
    assert economics.present_value(np.ones(years), rate) == pytest.approx((1 - (1 + rate) ** -years) / rate)


def test_savings_fall_to_zero_with_demand_and_hold_above_the_simulated_range():
    levels = np.array([0.8, 1.0])
    curves = {"AM": (levels, np.array([[10.0], [30.0]])), "PM": (levels, np.array([[4.0], [8.0]]))}
    hours = pd.DataFrame({"period": ["AM"] * 12 + ["PM"] * 12, "scale": [0.0, 0.4, 0.8, 0.9, 1.0, 1.4] * 4})
    saved = economics.daily_savings(curves, hours)
    assert saved[:6] == pytest.approx([0, 5, 10, 20, 30, 30])
    assert saved[12:18] == pytest.approx([0, 2, 4, 6, 8, 8])


def test_afternoon_counts_exceed_the_forecast():
    hours = economics.hourly_demand()
    assert (hours.scale[hours.period == "PM"] > 1).sum() == 8
    assert hours.scale[:12].max() < 1
