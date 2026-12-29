"""Summarize the experiment into results/summary.json, which the README and website read."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from old_milton import data, economics, replication
from old_milton.experiment import SWEEP

ENDS = ("north_point", "kimball_bridge")
CASES = {"four_lane": ("four_lane", "no_build"), "six_lane_same_demand": ("six_lane", "no_build"),
         "six_lane_build_demand": ("six_lane", "build")}


def interval(values) -> dict:
    """Mean and 95% t-interval across seeds."""
    v = np.asarray(values, dtype=float)
    half = stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / np.sqrt(len(v))
    return {"mean": round(float(v.mean()), 2), "low": round(float(v.mean() - half), 2),
            "high": round(float(v.mean() + half), 2)}


def paired(runs: pd.DataFrame, year: int, period: str, a: str, b: str, column: str) -> dict:
    """Seed-by-seed difference a - b. The same seed means the same trips when demand is equal."""
    def pick(case):
        design, kind = CASES[case]
        r = runs[(runs.design == design) & (runs.condition == f"{year}_{kind}") & (runs.period == period)]
        return r.set_index("seed")[column].sort_index()

    return interval(pick(a) - pick(b))


def main_results(runs: pd.DataFrame) -> list[dict]:
    out = []
    for year in (2027, 2047):
        for period in ("AM", "PM"):
            row = {"year": year, "period": period}
            for case, (design, kind) in CASES.items():
                r = runs[(runs.design == design) & (runs.condition == f"{year}_{kind}") & (runs.period == period)]
                row[case] = {"delay_per_vehicle": interval(r.delay_per_vehicle),
                             "delay_hours": interval(r.delay_hours),
                             "main": round(r.main_delay_per_vehicle.mean(), 1),
                             "side": round(r.side_delay_per_vehicle.mean(), 1),
                             "eb_minutes": round(r.eb_through_minutes.mean(), 2),
                             "wb_minutes": round(r.wb_through_minutes.mean(), 2),
                             "cycle": float(r.cycle.iloc[0]), "teleports": int(r.teleports.sum()),
                             "unfinished": int(r.unfinished.sum())}
            row["saving_per_vehicle"] = paired(runs, year, period, "four_lane", "six_lane_same_demand",
                                               "delay_per_vehicle")
            row["saving_hours"] = paired(runs, year, period, "four_lane", "six_lane_same_demand", "delay_hours")
            row["saving_hours_build_demand"] = paired(runs, year, period, "four_lane", "six_lane_build_demand",
                                                      "delay_hours")
            out.append(row)
    return out


def sweep_results(runs: pd.DataFrame) -> list[dict]:
    out = []
    for period in ("AM", "PM"):
        for scale in SWEEP:
            row = {"period": period, "scale": scale}
            for design in ("four_lane", "six_lane"):
                r = runs[(runs.design == design) & (runs.period == period) & np.isclose(runs.scale, scale)]
                row[design] = interval(r.delay_per_vehicle)
            out.append(row)
    return out


def gdot_results() -> dict:
    """What GDOT's own Synchro reports say about the benefit of widening."""
    corridor = replication.corridor_delay()
    wide = corridor.pivot_table(index=["condition", "period"], columns="signal", values="delay_hours")[data.SIGNALS]
    signals = []
    for (condition, period), row in wide.iterrows():
        for signal, hours in row.items():
            signals.append({"condition": condition, "period": period, "signal": signal, "name": data.NAMES[signal],
                            "delay_hours": None if np.isnan(hours) else round(hours, 1)})
    # Cotton Creek has no opening-year build report, so opening-year totals leave it out on both sides.
    totals = {}
    for year in (2027, 2047):
        for period in ("AM", "PM"):
            columns = [s for s in data.SIGNALS if not (year == 2027 and s == "cotton_creek")]
            a, b = (wide.loc[(f"{year}_{k}", period), columns].sum() for k in ("no_build", "build"))
            today = wide.loc[(f"{year}_no_build", period)]
            share = today[list(ENDS)].sum() / today.sum()
            totals[f"{year}_{period}"] = {"no_build_hours": round(a, 1), "build_hours": round(b, 1),
                                          "end_signal_share": round(share, 3)}
    gaps = replication.summary_table_gaps()
    build = ~gaps.condition.str.contains("no_build")
    mismatch = gaps.difference.abs() > 0.05
    timing = replication.signal_timing()
    return {"signals": signals, "totals": totals,
            "summary_table": {"build_reports": int(build.sum()), "build_mismatches": int((mismatch & build).sum()),
                              "no_build_reports": int((~build).sum()),
                              "no_build_mismatches": int((mismatch & ~build).sum())},
            "overfull_reports": [{"condition": c, "period": p, "signal": s, "ring_sum": round(r.ring_sum, 1)}
                                 for (c, p, s), r in timing[timing.overfull].iterrows()]}


def replication_results() -> dict:
    r = replication.replicate()
    r = r[r.included]
    e = r.error.abs()
    return {"lane_groups": len(r), "median_error": round(e.median(), 3), "mean_error": round(e.mean(), 2),
            "within_2s": round((e < 2).mean(), 3), "correlation": round(r.computed.corr(r.published), 4),
            "points": [[round(a, 1), round(b, 1)] for a, b in zip(r.published, r.computed, strict=True)]}


def validation_results(runs: pd.DataFrame, movements: pd.DataFrame) -> dict:
    """Compare the four-lane simulation under GDOT's timing with GDOT's volumes and delays."""
    m = movements[movements.source == "gdot"]
    seeds = m.seed.nunique()
    flows = m.groupby(["condition", "period", "signal", "movement"])["count"].sum() / seeds
    volumes = data.turning_movements().sort_index()
    geh = []
    for (condition, period, signal, movement), flow in flows.items():
        row = volumes.loc[(condition, period, signal)]
        target = row[movement] + (row[movement[:2] + "U"] if movement.endswith("L") else 0)
        geh.append(np.sqrt(2 * (flow - target) ** 2 / max(flow + target, 1)))
    delay = m.assign(total=m["count"] * m["mean"]).groupby(["condition", "period", "signal"])[["total", "count"]].sum()
    reports = data.reports().set_index(["condition", "period", "signal"]).intersection_delay
    rows = [{"condition": c, "period": p, "signal": s, "name": data.NAMES[s],
             "simulated": round(r.total / r["count"], 1), "gdot": float(reports[c, p, s])}
            for (c, p, s), r in delay.iterrows() if (c, p, s) in reports.index]
    existing = m[(m.condition == "2020") & (m.period == "AM")]
    link = existing[(existing.signal == "cotton_creek") & existing.movement.str.startswith("WB")]
    counts = data.station_counts()
    observed = np.mean([sum(counts["lanes"][lane][h][d] for lane in ("Westbound Slow", "Westbound Fast"))
                        for h in (7, 8) for d in (0, 1)])
    return {"geh_under_5": round(float(np.mean(np.array(geh) < 5)), 3), "movements": len(geh), "signals": rows,
            "westbound_throughput": {"simulated": round(link["count"].sum() / seeds), "observed_2025": round(observed)},
            "teleports": int(runs.teleports.sum()), "vehicles": int(runs.vehicles.sum())}


def economics_results(sweep: pd.DataFrame) -> dict:
    hours, curves = economics.hourly_demand(), economics.savings_curves(sweep)
    saved = economics.daily_savings(curves, hours)
    draws = economics.uncertainty(curves, hours)
    central = economics.benefit(curves, hours)
    forecast = {p: economics.count_link_volume(p) for p in ("AM", "PM")}
    afternoon = hours[hours.period == "PM"]
    return {"daily_hours_saved": round(float(saved.sum()), 0), "hourly_saved": [round(float(v), 1) for v in saved],
            "hourly_scale": [round(float(v), 3) for v in hours.scale], "hourly_count": hours["count"].tolist(),
            "design_hour_forecast": forecast, "hours_above_pm_forecast": int((afternoon.scale > 1).sum()),
            "peak_pm_scale": round(float(afternoon.scale.max()), 3),
            "present_value": round(central), "low": round(np.percentile(draws, 5)),
            "high": round(np.percentile(draws, 95)),
            "project_cost": economics.PROJECT_COST, "draws": len(draws),
            "share_above_cost": round(float((draws > economics.PROJECT_COST).mean()), 3)}


def summarize(folder: Path = data.RESULTS / "simulation") -> dict:
    runs = {s: pd.read_csv(folder / f"{s}.csv") for s in ("cycles", "validate", "main", "sweep")}
    out = {
        "simulations": int(sum(len(r) for r in runs.values())),
        "vehicles_simulated": int(sum(r.vehicles.sum() for r in runs.values())),
        "main": main_results(runs["main"]),
        "sweep": sweep_results(runs["sweep"]),
        "gdot": gdot_results(),
        "replication": replication_results(),
        "validation": validation_results(runs["validate"], pd.read_csv(folder / "validate_movements.csv")),
        "economics": economics_results(runs["sweep"]),
    }
    (data.RESULTS / "summary.json").write_text(json.dumps(out, indent=1))
    return out
