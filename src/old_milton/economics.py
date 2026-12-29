"""Value the simulated delay savings over a day, a year and the project's life.

The simulation covers two design hours. To reach a full weekday, each of the 24 hours counted at GDOT
station 121-0312 in April 2025 is placed on the simulated delay-versus-demand curve. Only travel time
is valued: no crash, emissions, reliability, maintenance or construction effects.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from old_milton import data

VALUE_OF_TIME = 21.80  # 2024 USD per person-hour, all purposes (USDOT BCA Guidance, 2026 update)
OCCUPANCY = 1.34  # people per passenger vehicle, weekday peak (same source)
WEEKDAYS = 250
DISCOUNT = 0.07  # real (same source)
YEARS = 20
PROJECT_COST = 29_196_795  # GDOT concept estimate for the inside widening (2021 USD, PDF p. 14)
COUNT_LINK = ("cotton_creek", "vista_forest")  # the station sits between these signals


def count_link_volume(period: str, condition: str = "2027_no_build") -> float:
    """Two-way design-hour volume GDOT forecast on the link that holds the count station."""
    row = data.turning_movements().sort_index().loc[(condition, period, COUNT_LINK[0])]
    return float(row[data.DEPARTURES["E"]].sum() + row[data.APPROACHES["WB"]].sum())


def hourly_demand() -> pd.DataFrame:
    """Each counted hour as a multiple of GDOT's 2027 design hour. Mornings use the AM pattern."""
    counts = np.mean(data.station_counts()["all_lanes"], axis=1)
    period = np.where(np.arange(24) < 12, "AM", "PM")
    base = {p: count_link_volume(p) for p in ("AM", "PM")}
    return pd.DataFrame({"hour": range(24), "count": counts, "period": period,
                         "scale": [c / base[p] for c, p in zip(counts, period, strict=True)]})


def savings_curves(sweep: pd.DataFrame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Vehicle-hours saved per design hour by six lanes: demand levels, and one column per seed."""
    out = {}
    for period in ("AM", "PM"):
        runs = sweep[sweep.period == period]
        wide = runs.pivot_table(index="scale", columns=["seed", "design"], values="delay_hours")
        saved = wide.xs("four_lane", axis=1, level="design") - wide.xs("six_lane", axis=1, level="design")
        out[period] = (saved.index.to_numpy(), saved.to_numpy())
    return out


def daily_savings(curves: dict, hours: pd.DataFrame, growth: float = 1.0, picks: dict | None = None) -> np.ndarray:
    """Vehicle-hours saved in each hour of a weekday. `picks` resamples seeds for uncertainty."""
    out = np.zeros(24)
    for period, (scale, saved) in curves.items():
        mean = saved[:, picks[period] if picks else slice(None)].mean(axis=1)
        rows = (hours.period == period).to_numpy()
        level = hours.scale.to_numpy()[rows] * growth
        # Below the simulated range, let savings fall to zero with demand. Above it, hold the last value.
        out[rows] = np.where(level < scale[0], mean[0] * level / scale[0], np.interp(level, scale, mean))
    return out


def present_value(annual: np.ndarray, rate: float = DISCOUNT) -> float:
    return float(np.sum(annual / (1 + rate) ** np.arange(1, len(annual) + 1)))


def benefit(curves: dict, hours: pd.DataFrame, growth=0.005, value=VALUE_OF_TIME, occupancy=OCCUPANCY,
            days=WEEKDAYS, rate=DISCOUNT, years=YEARS, picks=None) -> float:
    """Present value of travel time saved. Growth of 0.5% a year matches GDOT's 2027-2047 forecast."""
    anchors = np.array([0, years // 2, years])
    levels = [daily_savings(curves, hours, (1 + growth) ** a, picks).sum() for a in anchors]
    yearly = np.interp(np.arange(1, years + 1), anchors, levels) * days * occupancy * value
    return present_value(yearly, rate)


def uncertainty(curves: dict, hours: pd.DataFrame, draws: int = 2000, seed: int = 1) -> np.ndarray:
    """Sample the valuation inputs and simulation noise together."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(draws):
        picks = {p: rng.integers(0, c[1].shape[1], c[1].shape[1]) for p, c in curves.items()}
        out.append(benefit(curves, hours, growth=rng.uniform(0, 0.01), value=rng.uniform(20.10, 23.50),
                           occupancy=rng.uniform(1.2, 1.5), days=rng.integers(240, 261),
                           rate=rng.uniform(0.03, 0.07), picks=picks))
    return np.array(out)
